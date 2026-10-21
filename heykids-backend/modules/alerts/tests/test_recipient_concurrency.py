"""M7.2: concurrencia real entre revocación y selección de destinatarios."""

import uuid
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutureTimeout
from threading import Event
from unittest.mock import patch

from django.db import connections
from django.test import TransactionTestCase
from django.utils import timezone

from modules.alerts.materialization_services import (
    materialize_alerts_for_decision,
)
from modules.alerts.models import (
    Alert,
    AlertAudienceCapture,
    AlertRecipient,
)
from modules.alerts import recipient_services
from modules.alerts.read_services import get_authorized_alert_summary
from modules.alerts.recipient_services import select_alert_recipients
from modules.families.authorization import family_authorization_transaction
from modules.families.models import (
    Family,
    GuardianRelationship,
    RelationshipStatus,
)
from modules.messaging.tests.test_m5_child_adult_moderation import (
    ChildAdultModerationFixtureMixin,
)
from modules.moderation.models import ModerationDecision


PRIORITY_TEXT = "Me dijo: te voy a matar"


class AlertRecipientConcurrencyTests(
    ChildAdultModerationFixtureMixin,
    TransactionTestCase,
):
    """Las transacciones deben observar el orden de la compuerta compartida."""

    def setUp(self):
        self.create_fixture(
            prefix=f"m7.rc.{uuid.uuid4().hex[:8]}"
        )
        self.double_guardianship()

        conversation = self.resolve_guardian_conversation()

        sent = self.send(
            conversation,
            sender=self.child,
            body=PRIORITY_TEXT,
            client_message_id=uuid.uuid4(),
        )

        decision = ModerationDecision.objects.get(
            message=sent.message
        )

        # Es idempotente incluso si on_commit ya produjo la alerta.
        materialize_alerts_for_decision(
            decision_id=decision.pk
        )

        self.alert = Alert.objects.get(
            trigger_decision=decision,
            subject_child=self.child,
        )

        capture = AlertAudienceCapture.objects.get(
            moderation_decision=decision,
            subject_child=self.child,
        )

        self.assertIsNotNone(capture.completed_at)

        # El adulto participante está excluido de las concesiones
        # automáticas. Seleccionamos al otro tutor.
        self.candidate = (
            capture.candidates
            .exclude(guardian_id=conversation.adult_id)
            .get()
        )

        self.revoking_guardian_id = conversation.adult_id

    def test_committed_revocation_wins_before_recipient_selection(self):
        """M7 espera la compuerta y observa la tutela ya revocada."""

        started = Event()

        def run_selection():
            try:
                started.set()
                return select_alert_recipients(
                    alert_id=self.alert.pk
                )
            finally:
                # Cada thread tiene su propia conexión Django.
                connections.close_all()

        with ThreadPoolExecutor(max_workers=1) as pool:
            with family_authorization_transaction():
                locked_family = (
                    Family.objects
                    .select_for_update()
                    .get(pk=self.candidate.capture.family_id)
                )

                self.assertIsNotNone(locked_family)

                updated = GuardianRelationship.objects.filter(
                    pk=self.candidate.guardian_relationship_id,
                    status=RelationshipStatus.ACTIVE,
                ).update(
                    status=RelationshipStatus.REVOKED,
                    revoked_at=timezone.now(),
                    revoked_by_id=self.revoking_guardian_id,
                )

                self.assertEqual(updated, 1)

                # La selección se ejecuta en otra conexión PostgreSQL.
                future = pool.submit(run_selection)

                self.assertTrue(
                    started.wait(timeout=5),
                    "El thread de selección no comenzó.",
                )

                # Mientras Families conserva la compuerta,
                # M7 no debe poder terminar su transacción.
                with self.assertRaises(FutureTimeout):
                    future.result(timeout=0.3)

            # Aquí Families confirma su transacción y libera
            # el advisory lock. Ahora M7 puede continuar.
            result = future.result(timeout=10)

        self.assertEqual(result.created, 0)
        self.assertEqual(result.revoked, 1)
        self.assertEqual(
            set(result.active_recipient_ids),
            {self.revoking_guardian_id},
        )

        # El post-commit ya creó el grant antes de esta prueba.
        # La revocación conserva el historial e invalida el acceso.
        grant = AlertRecipient.objects.get(
            alert=self.alert,
            recipient_id=self.candidate.guardian_id,
        )
        self.assertIsNotNone(grant.access_revoked_at)

        self.assertIsNone(
            get_authorized_alert_summary(
                alert_id=self.alert.pk,
                guardian_id=self.candidate.guardian_id,
            )
        )


    def test_selection_then_revocation_blocks_subsequent_read(self):
        """Una concesión anterior no sobrevive como permiso vigente."""

        selection_inside_gate = Event()
        release_selection = Event()
        revocation_started = Event()

        original_check = recipient_services._candidate_is_current

        def paused_candidate_check(*args, **kwargs):
            # La selección ya adquirió la compuerta compartida.
            selection_inside_gate.set()

            if not release_selection.wait(timeout=10):
                raise AssertionError(
                    "Timeout esperando liberar la selección."
                )

            return original_check(*args, **kwargs)

        def run_selection():
            try:
                return select_alert_recipients(
                    alert_id=self.alert.pk
                )
            finally:
                connections.close_all()

        family_id = self.candidate.capture.family_id
        relationship_id = self.candidate.guardian_relationship_id
        guardian_id = self.candidate.guardian_id

        def run_revocation():
            try:
                revocation_started.set()

                with family_authorization_transaction():
                    Family.objects.select_for_update().get(
                        pk=family_id
                    )

                    return GuardianRelationship.objects.filter(
                        pk=relationship_id,
                        status=RelationshipStatus.ACTIVE,
                    ).update(
                        status=RelationshipStatus.REVOKED,
                        revoked_at=timezone.now(),
                        revoked_by_id=self.revoking_guardian_id,
                    )
            finally:
                connections.close_all()

        with patch.object(
            recipient_services,
            "_candidate_is_current",
            side_effect=paused_candidate_check,
        ):
            with ThreadPoolExecutor(max_workers=2) as pool:
                try:
                    selection_future = pool.submit(
                        run_selection
                    )

                    self.assertTrue(
                        selection_inside_gate.wait(timeout=5),
                        "La selección no ingresó a la compuerta.",
                    )

                    revocation_future = pool.submit(
                        run_revocation
                    )

                    self.assertTrue(
                        revocation_started.wait(timeout=5),
                        "La revocación no comenzó.",
                    )

                    # Families no puede confirmar mientras M7
                    # conserva la compuerta de autorización.
                    with self.assertRaises(FutureTimeout):
                        revocation_future.result(timeout=0.3)

                finally:
                    release_selection.set()

                selected = selection_future.result(timeout=10)
                revoked = revocation_future.result(timeout=10)

        # El grant ya existe por la integración post-commit.
        # La selección concurrente debe ser idempotente.
        self.assertEqual(selected.created, 0)
        self.assertIn(
            guardian_id,
            selected.active_recipient_ids,
        )
        self.assertEqual(revoked, 1)

        # La concesión existe y todavía no fue reconciliada.
        grant = AlertRecipient.objects.get(
            alert=self.alert,
            recipient_id=guardian_id,
        )
        self.assertIsNone(grant.access_revoked_at)

        # La autorización efectiva debe denegar la lectura.
        summary = get_authorized_alert_summary(
            alert_id=self.alert.pk,
            guardian_id=guardian_id,
        )
        self.assertIsNone(summary)
