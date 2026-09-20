
"""M4.5.19 — Concurrencia real de supervisión y revocación.

Ejecutar sobre PostgreSQL mediante TransactionTestCase.

Comprueba que una lectura supervisada mantiene la compuerta
compartida y que una revocación no puede atravesarla hasta
que finaliza la transacción de lectura.
"""

import threading
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

from django.db import connection, connections
from django.test import TransactionTestCase
from django.utils import timezone

from modules.accounts.models import User
from modules.common.locking import (
    AUTHORIZATION_LOCK_KEY,
    AUTHORIZATION_LOCK_NAMESPACE,
)
from modules.families.authorization import (
    family_authorization_transaction,
)
from modules.families.models import (
    Family,
    FamilyMembership,
    GuardianRelationship,
    GuardianRole,
    RelationshipStatus,
)
from modules.messaging.exceptions import ConversationNotFoundError
from modules.messaging.models import (
    Conversation,
    ConversationType,
)
from modules.messaging.supervision_services import (
    get_supervised_conversation,
)


class M45SupervisionConcurrencyTests(TransactionTestCase):
    databases = {"default"}

    def setUp(self):
        self.primary = User.objects.create_adult(
            email="supervision.conc.primary@example.com",
            alias="supervision.conc.primary",
            password="SecurePassword123!",
        )

        self.secondary = User.objects.create_adult(
            email="supervision.conc.secondary@example.com",
            alias="supervision.conc.secondary",
            password="SecurePassword123!",
        )

        self.child = User.objects.create_child(
            alias="supervision.conc.child",
        )

        self.family = Family.objects.create(
            name="Supervision Concurrency",
            created_by=self.primary,
        )

        for user in (
            self.primary,
            self.secondary,
            self.child,
        ):
            FamilyMembership.objects.create(
                family=self.family,
                user=user,
            )

        GuardianRelationship.objects.create(
            family=self.family,
            guardian=self.primary,
            child=self.child,
            role=GuardianRole.PRIMARY,
            created_by=self.primary,
        )

        self.secondary_relationship = (
            GuardianRelationship.objects.create(
                family=self.family,
                guardian=self.secondary,
                child=self.child,
                role=GuardianRole.SECONDARY,
                created_by=self.primary,
            )
        )

        self.conversation = Conversation.objects.create(
            conversation_type=ConversationType.CHILD_ADULT,
            child=self.child,
            adult=self.primary,
        )

    def _read_conversation(self):
        try:
            return get_supervised_conversation(
                guardian=self.secondary,
                child_id=self.child.pk,
                conversation_id=self.conversation.pk,
            )
        finally:
            connections.close_all()

    def _revoke_secondary(self, started, committed):
        try:
            started.set()

            with family_authorization_transaction():
                GuardianRelationship.objects.filter(
                    pk=self.secondary_relationship.pk,
                ).update(
                    status=RelationshipStatus.REVOKED,
                    revoked_by=self.primary,
                    revoked_at=timezone.now(),
                )

            committed.set()
        finally:
            connections.close_all()

    def test_revocation_waits_for_supervised_read(self):
        """La revocación espera mientras la lectura posee la compuerta."""

        read_inside_gate = threading.Event()
        release_read = threading.Event()

        revocation_started = threading.Event()
        revocation_committed = threading.Event()

        from modules.messaging import supervision_services

        original_to_view = (
            supervision_services._conversation_to_view
        )

        def hold_read_inside_gate(**kwargs):
            # Esta función se ejecuta después de comprobar
            # la tutela vigente y dentro de la transacción
            # de lectura supervisada.
            read_inside_gate.set()

            if not release_read.wait(timeout=10):
                raise TimeoutError(
                    "La lectura no recibió la señal de liberación."
                )

            return original_to_view(**kwargs)

        with patch(
            "modules.messaging.supervision_services."
            "_conversation_to_view",
            side_effect=hold_read_inside_gate,
        ):
            with ThreadPoolExecutor(max_workers=2) as executor:
                try:
                    read_future = executor.submit(
                        self._read_conversation
                    )

                    self.assertTrue(
                        read_inside_gate.wait(timeout=10),
                        "La lectura no ingresó en la compuerta.",
                    )

                    # La conexión del test es independiente
                    # de la conexión del hilo lector.
                    #
                    # Mientras la lectura permanece detenida,
                    # la compuerta debe estar ocupada.
                    with connection.cursor() as cursor:
                        cursor.execute(
                            """
                            SELECT pg_try_advisory_xact_lock(%s, %s)
                            """,
                            [
                                AUTHORIZATION_LOCK_NAMESPACE,
                                AUTHORIZATION_LOCK_KEY,
                            ],
                        )

                        lock_available = cursor.fetchone()[0]

                    self.assertFalse(
                        lock_available,
                        "La lectura no mantiene el advisory lock.",
                    )

                    revoke_future = executor.submit(
                        self._revoke_secondary,
                        revocation_started,
                        revocation_committed,
                    )

                    self.assertTrue(
                        revocation_started.wait(timeout=10),
                        "La revocación no comenzó.",
                    )

                    # La revocación no debe completar mientras
                    # la lectura mantiene el advisory lock.
                    self.assertFalse(
                        revocation_committed.wait(timeout=0.3),
                        "La revocación atravesó la compuerta.",
                    )

                    release_read.set()

                    read_result = read_future.result(timeout=10)
                    revoke_future.result(timeout=10)

                finally:
                    # Evita dejar hilos bloqueados si falla
                    # alguna aserción intermedia.
                    release_read.set()

        self.assertEqual(
            read_result.id,
            self.conversation.pk,
        )

        self.assertTrue(
            revocation_committed.is_set(),
        )

        self.secondary_relationship.refresh_from_db()

        self.assertEqual(
            self.secondary_relationship.status,
            RelationshipStatus.REVOKED,
        )

        # Tras el COMMIT de la revocación, una consulta nueva
        # debe volver a evaluar la autorización y fallar.
        with self.assertRaises(ConversationNotFoundError):
            get_supervised_conversation(
                guardian=self.secondary,
                child_id=self.child.pk,
                conversation_id=self.conversation.pk,
            )