import uuid
from unittest.mock import patch

from django.db import transaction
from django.db.models.deletion import ProtectedError
from django.test import TransactionTestCase

from modules.accounts.models import User
from modules.audit.models import AuditEvent
from modules.audit.services import record_audit_event


class AuditServiceTests(TransactionTestCase):
    """
    Pruebas de persistencia y atomicidad de Audit.

    TransactionTestCase permite comprobar el comportamiento
    real dentro y fuera de transaction.atomic().
    """

    def setUp(self):
        self.actor = User.objects.create_adult(
            email="audit.actor@example.com",
            alias="audit.actor",
            password="TestPassword123!",
        )

        self.child = User.objects.create_child(
            alias="audit.child",
        )

    def _record_event(self, *, operation_id=None):
        return record_audit_event(
            operation_id=operation_id or uuid.uuid4(),
            actor_id=self.actor.pk,
            event_type="adult_contact.suspended",
            resource_type="adult_contact_relationship",
            resource_id=uuid.uuid4(),
            child_id=self.child.pk,
            adult_id=self.actor.pk,
            metadata={
                "reason": "guardian_request",
            },
        )

    def test_aud_001_creates_event_inside_transaction(self):
        """
        AUD-001:
        Un evento válido se registra dentro de una
        transacción y conserva sus referencias.
        """

        operation_id = uuid.uuid4()

        with transaction.atomic():
            event = self._record_event(
                operation_id=operation_id,
            )

        saved = AuditEvent.objects.get(
            pk=event.pk,
        )

        self.assertEqual(
            saved.operation_id,
            operation_id,
        )

        self.assertEqual(
            saved.actor_id,
            self.actor.pk,
        )

        self.assertEqual(
            saved.child_id,
            self.child.pk,
        )

        self.assertEqual(
            saved.adult_id,
            self.actor.pk,
        )

        self.assertEqual(
            saved.event_type,
            "adult_contact.suspended",
        )

        self.assertEqual(
            saved.resource_type,
            "adult_contact_relationship",
        )

        self.assertEqual(
            saved.metadata,
            {"reason": "guardian_request"},
        )

        self.assertIsNotNone(
            saved.created_at,
        )

        self.assertEqual(
            AuditEvent.objects.filter(
                operation_id=operation_id,
            ).count(),
            1,
        )

    def test_aud_002_rejects_call_without_transaction(self):
        """
        AUD-002:
        El servicio no permite registrar eventos
        fuera de una transacción explícita.
        """

        operation_id = uuid.uuid4()

        with self.assertRaisesRegex(
            RuntimeError,
            "transaccion activa",
        ):
            self._record_event(
                operation_id=operation_id,
            )

        self.assertFalse(
            AuditEvent.objects.filter(
                operation_id=operation_id,
            ).exists(),
        )

    def test_aud_003_rollback_removes_audit_event(self):
        """
        AUD-003:
        Si la transacción falla después del registro,
        el evento debe revertirse.
        """

        operation_id = uuid.uuid4()

        with self.assertRaisesRegex(
            RuntimeError,
            "simulated transaction failure",
        ):
            with transaction.atomic():
                self._record_event(
                    operation_id=operation_id,
                )

                raise RuntimeError(
                    "simulated transaction failure"
                )

        self.assertFalse(
            AuditEvent.objects.filter(
                operation_id=operation_id,
            ).exists(),
        )

    def test_aud_004_audit_failure_rolls_back_business_change(self):
        """
        AUD-004:
        Si Audit falla, una modificación administrativa
        dentro de la misma transacción no debe persistir.
        """

        original_alias = self.actor.alias
        changed_alias = "audit.actor.changed"

        with self.assertRaisesRegex(
            RuntimeError,
            "simulated audit failure",
        ):
            with transaction.atomic():

                # Modificación representativa de negocio.
                # Todavía no existen los servicios
                # administrativos de M4.5.

                User.objects.filter(
                    pk=self.actor.pk,
                ).update(
                    alias=changed_alias,
                )

                with patch(
                    "modules.audit.services."
                    "AuditEvent.objects.create",
                    side_effect=RuntimeError(
                        "simulated audit failure"
                    ),
                ):
                    self._record_event()

        self.actor.refresh_from_db()

        self.assertEqual(
            self.actor.alias,
            original_alias,
        )

        self.assertEqual(
            AuditEvent.objects.count(),
            0,
        )

    def test_aud_005_protects_referenced_actor(self):
        """
        AUD-005:
        La referencia histórica del evento impide
        eliminar mediante el ORM al actor asociado.
        """

        with transaction.atomic():
            event = self._record_event()

        with self.assertRaises(ProtectedError):
            self.actor.delete()

        self.assertTrue(
            User.objects.filter(
                pk=self.actor.pk,
            ).exists(),
        )

        self.assertTrue(
            AuditEvent.objects.filter(
                pk=event.pk,
            ).exists(),
        )
