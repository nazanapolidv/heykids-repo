import uuid
from concurrent.futures import ThreadPoolExecutor
from threading import Event

from django.db import (
    connection,
    connections,
    transaction,
)
from django.test import TransactionTestCase

from modules.accounts.models import User

from modules.common.locking import (
    AUTHORIZATION_LOCK_NAMESPACE,
    AUTHORIZATION_LOCK_KEY,
)

from modules.contacts.adult_models import (
    AdultContactOperation,
)

from modules.contacts.adult_operation_services import (
    execute_adult_contact_operation,
)


class AdultAuthorizationGateTests(TransactionTestCase):
    """
    Comprueba la compuerta de autorizacion de M4.5
    mediante conexiones independientes a PostgreSQL.

    No utiliza mocks ni esperas temporales para
    determinar la disponibilidad del advisory lock.
    """

    def setUp(self):
        self.child = User.objects.create_child(
            alias="adop.gate.child",
        )

        self.adult = User.objects.create_adult(
            email="adop.gate.adult@example.com",
            alias="adop.gate.adult",
            password="TestPassword123!",
        )

        self.guardian = User.objects.create_adult(
            email="adop.gate.guardian@example.com",
            alias="adop.gate.guardian",
            password="TestPassword123!",
        )

        self.operation_id = uuid.uuid4()
        self.resource_id = uuid.uuid4()

        self.gate_held = Event()
        self.release_operation = Event()

        self.worker_backend_pid = None

    def _perform_new(self, operation_id):
        """
        Se ejecuta dentro de authorization_transaction().

        Mantiene abierta la transaccion para permitir
        que otra conexion compruebe la compuerta.
        """

        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT pg_backend_pid()"
            )

            self.worker_backend_pid = (
                cursor.fetchone()[0]
            )

        self.gate_held.set()

        if not self.release_operation.wait(
            timeout=15,
        ):
            raise RuntimeError(
                "Timeout esperando liberar la operacion"
            )

        return self.resource_id

    def _worker(self):
        """
        Ejecuta el servicio en una conexion independiente.
        """

        connections.close_all()

        try:
            return execute_adult_contact_operation(
                operation_id=self.operation_id,
                actor_id=self.guardian.pk,
                child_id=self.child.pk,
                adult_id=self.adult.pk,
                operation_type="SUSPEND",
                parameters={
                    "reason": "gate_test",
                },
                authorize_replay=lambda existing: True,
                perform_new=self._perform_new,
            )

        finally:
            self.release_operation.set()
            connections.close_all()

    def _try_acquire_gate(self):
        """
        Intenta adquirir la misma compuerta que utiliza
        authorization_transaction().

        No espera a que otro proceso libere el lock.
        """

        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT pg_try_advisory_xact_lock(
                    %s,
                    %s
                )
                """,
                [
                    AUTHORIZATION_LOCK_NAMESPACE,
                    AUTHORIZATION_LOCK_KEY,
                ],
            )

            return cursor.fetchone()[0]

    def test_adop_gate_001_lock_held_until_commit(self):
        """
        ADOP-GATE-001:

        Una operacion administrativa conserva el
        advisory lock hasta finalizar su transaccion.

        Otra conexion no puede adquirirlo mientras
        permanece ocupado.

        Despues del commit, el lock vuelve a estar
        disponible.
        """

        self.assertEqual(
            connection.vendor,
            "postgresql",
        )

        self.assertFalse(
            connection.in_atomic_block,
        )

        with ThreadPoolExecutor(
            max_workers=1,
        ) as executor:

            future = executor.submit(
                self._worker,
            )

            try:
                self.assertTrue(
                    self.gate_held.wait(timeout=10),
                    "La operacion no adquirio la compuerta.",
                )

                # El callback ya se esta ejecutando dentro
                # de la transaccion que posee el advisory lock.
                #
                # Consultamos desde una conexion diferente.

                with transaction.atomic():

                    with connection.cursor() as cursor:
                        cursor.execute(
                            "SELECT pg_backend_pid()"
                        )

                        main_backend_pid = (
                            cursor.fetchone()[0]
                        )

                    self.assertNotEqual(
                        main_backend_pid,
                        self.worker_backend_pid,
                        "La prueba requiere conexiones "
                        "PostgreSQL independientes.",
                    )

                    acquired_while_held = (
                        self._try_acquire_gate()
                    )

                    self.assertFalse(
                        acquired_while_held,
                        "Una segunda conexion adquirio "
                        "la compuerta mientras estaba ocupada.",
                    )

            finally:
                # Siempre liberamos el worker, incluso si
                # una asercion anterior falla.

                self.release_operation.set()

            result = future.result(timeout=15)

        self.assertEqual(
            result,
            (self.resource_id, False),
        )

        # La primera transaccion ya confirmo sus cambios.
        # La conexion principal intenta adquirir nuevamente
        # la misma compuerta.

        with transaction.atomic():

            acquired_after_commit = (
                self._try_acquire_gate()
            )

            self.assertTrue(
                acquired_after_commit,
                "La compuerta no quedo disponible "
                "despues del commit.",
            )

        self.assertEqual(
            AdultContactOperation.objects.filter(
                pk=self.operation_id,
            ).count(),
            1,
        )

        operation = AdultContactOperation.objects.get(
            pk=self.operation_id,
        )

        self.assertEqual(
            operation.result_reference,
            self.resource_id,
        )
