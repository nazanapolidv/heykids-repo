import uuid
from unittest.mock import patch

from django.db import transaction
from django.test import TransactionTestCase

from modules.accounts.models import User
from modules.audit.models import AuditEvent
from modules.audit.services import record_audit_event

from modules.contacts.adult_models import (
    AdultContactOperation,
    AdultContactOperationStatus,
)

from modules.contacts.adult_operation_services import (
    AdultOperationConflictError,
    AdultOperationIncompleteError,
    AdultOperationInvalidError,
    AdultOperationReplayDeniedError,
    _build_request_fingerprint,
    execute_adult_contact_operation,
)


class AdultOperationServiceTests(TransactionTestCase):
    """
    Pruebas de idempotencia y atomicidad de Contacts M4.5.

    Utiliza una modificacion representativa de negocio.

    No implementa ni valida todavia los procedimientos
    administrativos reales de autorizacion adulto-menor.
    """

    def setUp(self):
        self.child = User.objects.create_child(
            alias="adop.child",
        )

        self.adult = User.objects.create_adult(
            email="adop.adult@example.com",
            alias="adop.adult",
            password="TestPassword123!",
        )

        self.guardian = User.objects.create_adult(
            email="adop.guardian@example.com",
            alias="adop.guardian",
            password="TestPassword123!",
        )

        self.operation_id = uuid.uuid4()
        self.resource_id = uuid.uuid4()

        self.original_alias = self.child.alias
        self.changed_alias = "adop.child.updated"

        self.parameters = {
            "reason": "guardian_request",
            "source": "test",
        }

        self.business_calls = 0

    def authorize_replay(self, existing):
        """
        Politica de lectura representativa.

        La integracion real debera consultar la tutela
        y el alcance de autorizacion actualmente vigentes.
        """

        return (
            existing.actor_id == self.guardian.pk
            and existing.child_id == self.child.pk
            and existing.adult_id == self.adult.pk
        )

    def perform_new(self, operation_id):
        """
        Operacion de negocio representativa.

        Modifica un dato y registra Audit dentro de
        la transaccion administrativa existente.
        """

        self.business_calls += 1

        User.objects.filter(
            pk=self.child.pk,
        ).update(
            alias=self.changed_alias,
        )

        record_audit_event(
            operation_id=operation_id,
            actor_id=self.guardian.pk,
            event_type="adult_contact.test_operation",
            resource_type="adult_contact_relationship",
            resource_id=self.resource_id,
            child_id=self.child.pk,
            adult_id=self.adult.pk,
            metadata={
                "reason": "guardian_request",
            },
        )

        return self.resource_id

    def execute(
        self,
        *,
        operation_id=None,
        parameters=None,
        authorize_replay=None,
        perform_new=None,
    ):
        return execute_adult_contact_operation(
            operation_id=(
                operation_id
                if operation_id is not None
                else self.operation_id
            ),
            actor_id=self.guardian.pk,
            child_id=self.child.pk,
            adult_id=self.adult.pk,
            operation_type="SUSPEND",
            parameters=(
                parameters
                if parameters is not None
                else self.parameters
            ),
            authorize_replay=(
                authorize_replay
                if authorize_replay is not None
                else self.authorize_replay
            ),
            perform_new=(
                perform_new
                if perform_new is not None
                else self.perform_new
            ),
        )

    def test_adop_001_new_operation_commits_all_effects(self):
        """
        ADOP-001:
        Una operacion nueva confirma el cambio
        de negocio, Audit y su resultado idempotente.
        """

        result, replayed = self.execute()

        self.assertEqual(
            result,
            self.resource_id,
        )

        self.assertFalse(replayed)

        self.assertEqual(
            self.business_calls,
            1,
        )

        self.child.refresh_from_db()

        self.assertEqual(
            self.child.alias,
            self.changed_alias,
        )

        operation = AdultContactOperation.objects.get(
            pk=self.operation_id,
        )

        self.assertEqual(
            operation.status,
            AdultContactOperationStatus.COMPLETED,
        )

        self.assertEqual(
            operation.result_reference,
            self.resource_id,
        )

        self.assertIsNotNone(
            operation.completed_at,
        )

        self.assertEqual(
            len(operation.request_fingerprint),
            64,
        )

        self.assertEqual(
            AuditEvent.objects.filter(
                operation_id=self.operation_id,
            ).count(),
            1,
        )

    def test_adop_002_identical_retry_returns_previous_result(self):
        """
        ADOP-002:
        Un reintento identico recupera el resultado
        sin repetir la operacion ni la auditoria.
        """

        first_result, first_replayed = self.execute()

        reordered_parameters = {
            "source": "test",
            "reason": "guardian_request",
        }

        second_result, second_replayed = self.execute(
            parameters=reordered_parameters,
        )

        self.assertEqual(
            first_result,
            second_result,
        )

        self.assertFalse(first_replayed)
        self.assertTrue(second_replayed)

        self.assertEqual(
            self.business_calls,
            1,
        )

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

    def test_adop_003_reused_uuid_with_different_parameters_conflicts(self):
        """
        ADOP-003:
        Un UUID existente no puede reutilizarse
        con parametros administrativos diferentes.
        """

        self.execute()

        with self.assertRaises(
            AdultOperationConflictError
        ):
            self.execute(
                parameters={
                    "reason": "different_reason",
                    "source": "test",
                },
            )

        self.assertEqual(
            self.business_calls,
            1,
        )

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

    def test_adop_004_replay_requires_current_read_permission(self):
        """
        ADOP-004:
        Coincidir con el actor historico no concede
        automaticamente acceso al resultado anterior.
        """

        self.execute()

        def deny_replay(existing):
            return False

        with self.assertRaises(
            AdultOperationReplayDeniedError
        ):
            self.execute(
                authorize_replay=deny_replay,
            )

        self.assertEqual(
            self.business_calls,
            1,
        )

        self.assertEqual(
            AdultContactOperation.objects.count(),
            1,
        )

        self.assertEqual(
            AuditEvent.objects.count(),
            1,
        )

    def test_adop_005_pending_operation_is_not_replayed(self):
        """
        ADOP-005:
        Una operacion PENDING no puede recuperarse
        como si tuviera un resultado confirmado.
        """

        fingerprint = _build_request_fingerprint(
            actor_id=self.guardian.pk,
            child_id=self.child.pk,
            adult_id=self.adult.pk,
            operation_type="SUSPEND",
            parameters=self.parameters,
        )

        AdultContactOperation.objects.create(
            id=self.operation_id,
            actor=self.guardian,
            child=self.child,
            adult=self.adult,
            operation_type="SUSPEND",
            request_fingerprint=fingerprint,
            status=AdultContactOperationStatus.PENDING,
        )

        with self.assertRaises(
            AdultOperationIncompleteError
        ):
            self.execute()

        self.assertEqual(
            self.business_calls,
            0,
        )

        self.assertEqual(
            AuditEvent.objects.count(),
            0,
        )

        operation = AdultContactOperation.objects.get(
            pk=self.operation_id,
        )

        self.assertEqual(
            operation.status,
            AdultContactOperationStatus.PENDING,
        )

    def test_adop_006_audit_failure_rolls_back_business_change(self):
        """
        ADOP-006:
        Un fallo de Audit revierte el cambio de negocio
        y evita confirmar el registro idempotente.
        """

        with patch(
            "modules.audit.services."
            "AuditEvent.objects.create",
            side_effect=RuntimeError(
                "simulated audit failure"
            ),
        ):

            with self.assertRaisesRegex(
                RuntimeError,
                "simulated audit failure",
            ):
                self.execute()

        self.child.refresh_from_db()

        self.assertEqual(
            self.child.alias,
            self.original_alias,
        )

        self.assertFalse(
            AdultContactOperation.objects.filter(
                pk=self.operation_id,
            ).exists(),
        )

        self.assertFalse(
            AuditEvent.objects.filter(
                operation_id=self.operation_id,
            ).exists(),
        )

    def test_adop_007_invalid_uuid_is_rejected(self):
        """
        ADOP-007:
        El backend no debe generar automaticamente
        un UUID administrativo ausente o invalido.
        """

        with self.assertRaises(
            AdultOperationInvalidError
        ):
            self.execute(
                operation_id="not-a-valid-uuid",
            )

        self.assertEqual(
            self.business_calls,
            0,
        )

        self.assertEqual(
            AdultContactOperation.objects.count(),
            0,
        )

        self.assertEqual(
            AuditEvent.objects.count(),
            0,
        )

    def test_adop_008_rejects_incompatible_outer_transaction(self):
        """
        ADOP-008:
        El servicio no debe abrir la compuerta durable
        dentro de otra transaccion ya existente.
        """

        with self.assertRaises(RuntimeError):
            with transaction.atomic():
                self.execute()

        self.assertEqual(
            self.business_calls,
            0,
        )

        self.assertEqual(
            AdultContactOperation.objects.count(),
            0,
        )

        self.assertEqual(
            AuditEvent.objects.count(),
            0,
        )
