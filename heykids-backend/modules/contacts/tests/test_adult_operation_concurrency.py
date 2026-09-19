import uuid
from concurrent.futures import ThreadPoolExecutor
from threading import Event

from django.db import connections
from django.test import TransactionTestCase

from modules.accounts.models import User
from modules.audit.models import AuditEvent
from modules.audit.services import record_audit_event

from modules.contacts.adult_models import (
    AdultContactOperation,
)

from modules.contacts.adult_operation_services import (
    AdultOperationConflictError,
    execute_adult_contact_operation,
)


class AdultOperationConcurrencyTests(TransactionTestCase):
    """
    Pruebas de concurrencia administrativa M4.5.

    Cada worker utiliza una conexion independiente
    a PostgreSQL.

    La compuerta global debe serializar las operaciones
    y preservar la idempotencia administrativa.
    """

    def setUp(self):
        self.child = User.objects.create_child(
            alias="adop.concurrent.child",
        )

        self.adult = User.objects.create_adult(
            email="adop.concurrent.adult@example.com",
            alias="adop.concurrent.adult",
            password="TestPassword123!",
        )

        self.guardian = User.objects.create_adult(
            email="adop.concurrent.guardian@example.com",
            alias="adop.concurrent.guardian",
            password="TestPassword123!",
        )

        self.operation_id = uuid.uuid4()
        self.resource_id = uuid.uuid4()

        self.parameters = {
            "reason": "guardian_request",
        }

        self.original_alias = self.child.alias
        self.changed_alias = "adop.concurrent.updated"

        self.first_entered = Event()
        self.release_first = Event()
        self.second_started = Event()
        self.second_finished = Event()

        self.business_calls = []

    def _authorize_replay(self, existing):
        return (
            existing.actor_id == self.guardian.pk
            and existing.child_id == self.child.pk
            and existing.adult_id == self.adult.pk
        )

    def _perform_business(self, operation_id):
        """
        Operacion de negocio representativa.

        Ejecuta una modificacion y registra Audit
        dentro de la transaccion administrativa.
        """

        self.business_calls.append(operation_id)

        User.objects.filter(
            pk=self.child.pk,
        ).update(
            alias=self.changed_alias,
        )

        record_audit_event(
            operation_id=operation_id,
            actor_id=self.guardian.pk,
            event_type="adult_contact.concurrent_test",
            resource_type="adult_contact_relationship",
            resource_id=self.resource_id,
            child_id=self.child.pk,
            adult_id=self.adult.pk,
            metadata={
                "reason": "guardian_request",
            },
        )

        return self.resource_id

    def _perform_first(self, operation_id):
        """
        Mantiene abierta la primera transaccion
        mientras se inicia el segundo worker.
        """

        result = self._perform_business(
            operation_id,
        )

        self.first_entered.set()

        if not self.release_first.wait(timeout=10):
            raise RuntimeError(
                "Timeout esperando liberar la primera operacion"
            )

        return result

    def _execute(self, *, parameters, perform_new):
        return execute_adult_contact_operation(
            operation_id=self.operation_id,
            actor_id=self.guardian.pk,
            child_id=self.child.pk,
            adult_id=self.adult.pk,
            operation_type="SUSPEND",
            parameters=parameters,
            authorize_replay=self._authorize_replay,
            perform_new=perform_new,
        )

    def _first_worker(self, *, fail_after_wait=False):
        """
        Ejecuta la primera solicitud desde
        su propia conexion a PostgreSQL.
        """

        connections.close_all()

        try:

            if fail_after_wait:

                def perform_failing(operation_id):
                    self._perform_first(operation_id)

                    raise RuntimeError(
                        "simulated first operation failure"
                    )

                callback = perform_failing

            else:
                callback = self._perform_first

            return self._execute(
                parameters=self.parameters,
                perform_new=callback,
            )

        finally:
            self.release_first.set()
            connections.close_all()

    def _second_worker(self, *, parameters):
        """
        Inicia una segunda solicitud independiente.

        El evento second_started indica que el worker
        esta listo para invocar el servicio.
        """

        connections.close_all()

        try:
            self.second_started.set()

            return self._execute(
                parameters=parameters,
                perform_new=self._perform_business,
            )

        finally:
            self.second_finished.set()
            connections.close_all()

    def _start_competing_requests(
        self,
        executor,
        *,
        second_parameters,
        first_fails=False,
    ):
        """
        Inicia dos solicitudes mientras la primera
        mantiene abierta su transaccion.

        La liberacion se realiza en finally para
        evitar dejar bloqueado el primer worker
        cuando falla una asercion.
        """

        first_future = executor.submit(
            self._first_worker,
            fail_after_wait=first_fails,
        )

        try:
            self.assertTrue(
                self.first_entered.wait(timeout=10),
                "La primera operacion no llego al callback.",
            )

            second_future = executor.submit(
                self._second_worker,
                parameters=second_parameters,
            )

            self.assertTrue(
                self.second_started.wait(timeout=10),
                "La segunda operacion no se inicio.",
            )

            # Mientras la primera transaccion esta abierta,
            # la segunda no deberia poder confirmar.
            #
            # Esta espera acotada complementa las aserciones
            # deterministas sobre los resultados finales.

            self.assertFalse(
                self.second_finished.wait(timeout=0.2),
                "La segunda operacion finalizo antes "
                "de liberar la primera transaccion.",
            )

            return first_future, second_future

        finally:
            self.release_first.set()

    def _assert_single_committed_operation(self):
        self.assertEqual(
            AdultContactOperation.objects.filter(
                pk=self.operation_id,
            ).count(),
            1,
        )

        self.assertEqual(
            AuditEvent.objects.filter(
                operation_id=self.operation_id,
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

        self.child.refresh_from_db()

        self.assertEqual(
            self.child.alias,
            self.changed_alias,
        )

    def test_adop_conc_001_same_uuid_same_parameters(self):
        """
        ADOP-CONC-001:
        Dos solicitudes concurrentes identicas producen
        una unica intervencion confirmada.
        """

        with ThreadPoolExecutor(max_workers=2) as executor:

            first_future, second_future = (
                self._start_competing_requests(
                    executor,
                    second_parameters=self.parameters,
                )
            )

            first_result = first_future.result(timeout=15)
            second_result = second_future.result(timeout=15)

        self.assertEqual(
            first_result,
            (self.resource_id, False),
        )

        self.assertEqual(
            second_result,
            (self.resource_id, True),
        )

        self.assertEqual(
            len(self.business_calls),
            1,
        )

        self._assert_single_committed_operation()

    def test_adop_conc_002_same_uuid_different_parameters(self):
        """
        ADOP-CONC-002:
        Dos solicitudes concurrentes con el mismo UUID
        y distintos parametros no comparten resultado.
        """

        different_parameters = {
            "reason": "different_reason",
        }

        with ThreadPoolExecutor(max_workers=2) as executor:

            first_future, second_future = (
                self._start_competing_requests(
                    executor,
                    second_parameters=different_parameters,
                )
            )

            first_result = first_future.result(timeout=15)

            with self.assertRaises(
                AdultOperationConflictError
            ):
                second_future.result(timeout=15)

        self.assertEqual(
            first_result,
            (self.resource_id, False),
        )

        self.assertEqual(
            len(self.business_calls),
            1,
        )

        self._assert_single_committed_operation()

    def test_adop_conc_003_failed_first_operation_allows_retry(self):
        """
        ADOP-CONC-003:
        El rollback de la primera operacion libera
        la compuerta y permite que la segunda
        confirme el mismo UUID.
        """

        with ThreadPoolExecutor(max_workers=2) as executor:

            first_future, second_future = (
                self._start_competing_requests(
                    executor,
                    second_parameters=self.parameters,
                    first_fails=True,
                )
            )

            with self.assertRaisesRegex(
                RuntimeError,
                "simulated first operation failure",
            ):
                first_future.result(timeout=15)

            second_result = second_future.result(timeout=15)

        self.assertEqual(
            second_result,
            (self.resource_id, False),
        )

        # El callback inicial se ejecuto, pero sus cambios
        # fueron revertidos. El segundo callback ejecuto
        # una nueva operacion y confirmo su resultado.

        self.assertEqual(
            len(self.business_calls),
            2,
        )

        self._assert_single_committed_operation()
