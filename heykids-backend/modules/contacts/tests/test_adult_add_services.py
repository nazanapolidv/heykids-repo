import uuid
from unittest.mock import patch

from django.test import TransactionTestCase
from django.utils import timezone

from modules.accounts.models import User

from modules.families.models import (
    Family,
    FamilyMembership,
    GuardianRelationship,
    FamilyStatus,
    MembershipStatus,
    RelationshipStatus,
    GuardianRole,
)

from modules.contacts.adult_models import (
    AdultContactRequest,
    AdultContactRelationship,
    AdultContactOperation,
)

from modules.contacts.adult_add_services import (
    AdultAddContextError,
    AdultAddInvalidTargetError,
    AdultAddAlreadyPendingError,
    AdultAddExistingRelationshipError,
    create_adult_contact_request,
)

from modules.contacts.adult_operation_services import (
    AdultOperationConflictError,
    AdultOperationReplayDeniedError,
)

from modules.audit.models import AuditEvent


class AdultAddServiceTests(TransactionTestCase):
    """
    Pruebas funcionales de creacion de solicitudes ADD.

    No implementan ni verifican todavia las aprobaciones
    bilaterales ni la activacion de la autorizacion.
    """

    def setUp(self):
        self.guardian = User.objects.create_adult(
            email="add.guardian@example.com",
            alias="add.guardian",
            password="TestPassword123!",
        )

        self.child = User.objects.create_child(
            alias="add.child",
        )

        self.adult = User.objects.create_adult(
            email="add.contact@example.com",
            alias="add.contact",
            password="TestPassword123!",
        )

        self.family = Family.objects.create(
            name="ADD Test Family",
            created_by=self.guardian,
        )

        FamilyMembership.objects.create(
            family=self.family,
            user=self.guardian,
        )

        FamilyMembership.objects.create(
            family=self.family,
            user=self.child,
        )

        self.guardianship = (
            GuardianRelationship.objects.create(
                family=self.family,
                guardian=self.guardian,
                child=self.child,
                role=GuardianRole.PRIMARY,
                created_by=self.guardian,
            )
        )


        # Segundo tutor vigente del mismo menor.
        # Debe ser una cuenta distinta del PRIMARY.

        self.secondary = User.objects.create_adult(
            email="add.secondary@example.com",
            alias="add.secondary",
            password="TestPassword123!",
        )

        self.secondary_membership = (
            FamilyMembership.objects.create(
                family=self.family,
                user=self.secondary,
            )
        )

        self.secondary_guardianship = (
            GuardianRelationship.objects.create(
                family=self.family,
                guardian=self.secondary,
                child=self.child,
                role=GuardianRole.SECONDARY,
                created_by=self.guardian,
            )
        )

        self.operation_id = uuid.uuid4()

    def execute_add(
        self,
        *,
        operation_id=None,
        actor_id=None,
        child_id=None,
        adult_id=None,
        family_id=None,
    ):
        return create_adult_contact_request(
            operation_id=(
                self.operation_id
                if operation_id is None
                else operation_id
            ),
            actor_id=(
                self.guardian.pk
                if actor_id is None
                else actor_id
            ),
            child_id=(
                self.child.pk
                if child_id is None
                else child_id
            ),
            adult_id=(
                self.adult.pk
                if adult_id is None
                else adult_id
            ),
            family_id=(
                self.family.pk
                if family_id is None
                else family_id
            ),
        )

    def test_add_001_current_guardian_creates_pending_request(self):
        """
        ADD-001:
        La creacion genera una solicitud pendiente,
        Audit y el registro durable de idempotencia.
        """

        request_id, replayed = self.execute_add()

        self.assertFalse(replayed)

        request = AdultContactRequest.objects.get(
            pk=request_id,
        )

        self.assertEqual(request.operation, "ADD")
        self.assertEqual(request.status, "PENDING")
        self.assertEqual(
            request.adult_decision,
            "PENDING",
        )

        self.assertEqual(
            request.requested_by_id,
            self.guardian.pk,
        )

        self.assertEqual(
            AdultContactRelationship.objects.count(),
            0,
        )

        operation = AdultContactOperation.objects.get(
            pk=self.operation_id,
        )

        self.assertEqual(
            operation.result_reference,
            request_id,
        )

        self.assertEqual(
            operation.status,
            "COMPLETED",
        )

        self.assertEqual(
            AuditEvent.objects.filter(
                operation_id=self.operation_id,
                event_type="adult_contact.add_requested",
                resource_id=request_id,
            ).count(),
            1,
        )

    def test_add_002_identical_retry_does_not_duplicate_effects(self):
        """
        ADD-002:
        El mismo UUID recupera la solicitud original.
        """

        first_id, first_replayed = self.execute_add()

        second_id, second_replayed = self.execute_add()

        self.assertEqual(first_id, second_id)

        self.assertFalse(first_replayed)
        self.assertTrue(second_replayed)

        self.assertEqual(
            AdultContactRequest.objects.count(),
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

    def test_add_003_second_pending_request_is_rejected(self):
        """
        ADD-003:
        Una operacion nueva no duplica una solicitud
        ADD pendiente sobre la misma pareja.
        """

        self.execute_add()

        with self.assertRaises(
            AdultAddAlreadyPendingError
        ):
            self.execute_add(
                operation_id=uuid.uuid4(),
            )

        self.assertEqual(
            AdultContactRequest.objects.count(),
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

    def test_add_004_membership_without_guardianship_is_rejected(self):
        """
        ADD-004:
        La membresia familiar no concede autoridad
        administrativa sobre el menor.
        """

        outsider = User.objects.create_adult(
            email="add.member@example.com",
            alias="add.member",
            password="TestPassword123!",
        )

        FamilyMembership.objects.create(
            family=self.family,
            user=outsider,
        )

        with self.assertRaises(
            AdultAddContextError
        ):
            self.execute_add(
                actor_id=outsider.pk,
            )

        self.assertEqual(
            AdultContactRequest.objects.count(),
            0,
        )

        self.assertEqual(
            AuditEvent.objects.count(),
            0,
        )

    def test_add_005_inactive_adult_is_rejected(self):
        """
        ADD-005:
        El contacto invitado debe conservar
        una cuenta adulta activa.
        """

        self.adult.is_active = False

        self.adult.save(
            update_fields=["is_active"],
        )

        with self.assertRaises(
            AdultAddInvalidTargetError
        ):
            self.execute_add()

        self.assertEqual(
            AdultContactRequest.objects.count(),
            0,
        )

        self.assertEqual(
            AdultContactOperation.objects.count(),
            0,
        )

    def test_add_006_inactive_child_is_rejected(self):
        """
        ADD-006:
        No se inicia ADD para un menor inactivo.
        """

        self.child.is_active = False

        self.child.save(
            update_fields=["is_active"],
        )

        with self.assertRaises(
            AdultAddContextError
        ):
            self.execute_add()

        self.assertEqual(
            AdultContactRequest.objects.count(),
            0,
        )

    def test_add_007_wrong_family_context_is_rejected(self):
        """
        ADD-007:
        No se permite utilizar un contexto familiar
        diferente del contexto vigente del menor.
        """

        other_family = Family.objects.create(
            name="Unrelated Test Family",
            created_by=self.guardian,
        )

        with self.assertRaises(
            AdultAddContextError
        ):
            self.execute_add(
                family_id=other_family.pk,
            )

        self.assertEqual(
            AdultContactRequest.objects.count(),
            0,
        )

    def test_add_008_multiple_active_families_are_rejected(self):
        """
        ADD-008:
        La implementacion inicial exige un unico
        contexto familiar activo para el menor.
        """

        other_family = Family.objects.create(
            name="Second Active Test Family",
            created_by=self.guardian,
        )

        FamilyMembership.objects.create(
            family=other_family,
            user=self.child,
        )

        with self.assertRaises(
            AdultAddContextError
        ):
            self.execute_add()

        self.assertEqual(
            AdultContactRequest.objects.count(),
            0,
        )

    def test_add_009_existing_relationship_prevents_new_add(self):
        """
        ADD-009:
        Una relacion ACTIVE impide crear otra
        solicitud de incorporacion para la pareja.
        """

        now = timezone.now()

        source = AdultContactRequest.objects.create(
            family=self.family,
            child=self.child,
            adult=self.adult,
            requested_by=self.guardian,
            operation="ADD",
            status="APPROVED",
            adult_decision="ACCEPTED",
            adult_decided_at=now,
            resolved_at=now,
        )

        AdultContactRelationship.objects.create(
            child=self.child,
            adult=self.adult,
            source_request=source,
            status="ACTIVE",
        )

        with self.assertRaises(
            AdultAddExistingRelationshipError
        ):
            self.execute_add()

        self.assertEqual(
            AdultContactRequest.objects.count(),
            1,
        )

        self.assertEqual(
            AdultContactRelationship.objects.count(),
            1,
        )

    def test_add_010_audit_failure_rolls_back_add(self):
        """
        ADD-010:
        Un fallo de Audit revierte la solicitud
        y evita confirmar la idempotencia.
        """

        with patch(
            "modules.audit.services."
            "AuditEvent.objects.create",
            side_effect=RuntimeError(
                "simulated add audit failure"
            ),
        ):

            with self.assertRaisesRegex(
                RuntimeError,
                "simulated add audit failure",
            ):
                self.execute_add()

        self.assertEqual(
            AdultContactRequest.objects.count(),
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

    def test_add_011_revoked_guardian_cannot_replay(self):
        """
        ADD-011:
        Una operacion historica no concede permiso
        permanente para recuperar el resultado.
        """

        self.execute_add()

        GuardianRelationship.objects.filter(
            pk=self.guardianship.pk,
        ).update(
            status=RelationshipStatus.REVOKED,
            revoked_by=self.guardian,
            revoked_at=timezone.now(),
        )

        with self.assertRaises(
            AdultOperationReplayDeniedError
        ):
            self.execute_add()

        self.assertEqual(
            AdultContactRequest.objects.count(),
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

    def test_add_012_reused_uuid_with_other_family_conflicts(self):
        """
        ADD-012:
        El UUID identifica una operacion y un
        contexto familiar especificos.
        """

        self.execute_add()

        with self.assertRaises(
            AdultOperationConflictError
        ):
            self.execute_add(
                family_id=uuid.uuid4(),
            )

        self.assertEqual(
            AdultContactRequest.objects.count(),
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

    def test_add_013_request_persists_origin_family(self):
        """
        ADD-013:
        La solicitud conserva su familia de origen.
        """

        request_id, replayed = self.execute_add()

        self.assertFalse(replayed)

        request = AdultContactRequest.objects.get(
            pk=request_id,
        )

        self.assertEqual(
            request.family_id,
            self.family.pk,
        )

        self.assertEqual(
            AdultContactRelationship.objects.count(),
            0,
        )

    def test_add_014_missing_secondary_rejects_creation(self):
        """
        ADD-014:
        No se permite iniciar ADD cuando el menor
        solamente cuenta con un PRIMARY vigente.
        """

        self.secondary_guardianship.delete()

        with self.assertRaises(
            AdultAddContextError
        ):
            self.execute_add()

        self.assertEqual(
            AdultContactRequest.objects.count(),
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

    def test_add_015_inactive_secondary_rejects_creation(self):
        """
        ADD-015:
        Un SECONDARY con cuenta inactiva no cuenta
        para satisfacer la doble tutela.
        """

        self.secondary.is_active = False

        self.secondary.save(
            update_fields=["is_active"],
        )

        with self.assertRaises(
            AdultAddContextError
        ):
            self.execute_add()

        self.assertEqual(
            AdultContactRequest.objects.count(),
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

    def test_add_016_removed_secondary_membership_rejects_creation(self):
        """
        ADD-016:
        El SECONDARY debe conservar su membresia
        activa dentro de la familia de origen.
        """

        FamilyMembership.objects.filter(
            pk=self.secondary_membership.pk,
        ).update(
            status=MembershipStatus.REMOVED,
        )

        with self.assertRaises(
            AdultAddContextError
        ):
            self.execute_add()

        self.assertEqual(
            AdultContactRequest.objects.count(),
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

    def test_add_017_revoked_secondary_rejects_creation(self):
        """
        ADD-017:
        Una relacion de tutela revocada no cuenta
        para satisfacer la doble tutela vigente.
        """

        GuardianRelationship.objects.filter(
            pk=self.secondary_guardianship.pk,
        ).update(
            status=RelationshipStatus.REVOKED,
            revoked_by=self.guardian,
            revoked_at=timezone.now(),
        )

        with self.assertRaises(
            AdultAddContextError
        ):
            self.execute_add()

        self.assertEqual(
            AdultContactRequest.objects.count(),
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

    def test_add_018_historical_replay_after_secondary_loss(self):
        """
        ADD-018:
        La perdida posterior del SECONDARY no impide
        que el PRIMARY vigente recupere el identificador
        de una solicitud que ya habia iniciado.

        El reintento no crea otra solicitud ni concede
        una nueva autorizacion de comunicacion.
        """

        first_id, first_replayed = self.execute_add()

        self.assertFalse(first_replayed)

        GuardianRelationship.objects.filter(
            pk=self.secondary_guardianship.pk,
        ).update(
            status=RelationshipStatus.REVOKED,
            revoked_by=self.guardian,
            revoked_at=timezone.now(),
        )

        second_id, second_replayed = self.execute_add()

        self.assertEqual(
            first_id,
            second_id,
        )

        self.assertTrue(second_replayed)

        self.assertEqual(
            AdultContactRequest.objects.count(),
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

        self.assertEqual(
            AdultContactRelationship.objects.count(),
            0,
        )

    def test_add_019_current_secondary_can_initiate(self):
        """
        ADD-019:
        Un SECONDARY vigente tambien puede iniciar
        una solicitud ADD cuando existe un PRIMARY
        valido dentro del mismo contexto familiar.
        """

        request_id, replayed = self.execute_add(
            actor_id=self.secondary.pk,
        )

        self.assertFalse(replayed)

        request = AdultContactRequest.objects.get(
            pk=request_id,
        )

        self.assertEqual(
            request.requested_by_id,
            self.secondary.pk,
        )

        self.assertEqual(
            request.family_id,
            self.family.pk,
        )

        self.assertEqual(
            AdultContactRelationship.objects.count(),
            0,
        )

    def test_add_020_missing_primary_rejects_secondary_request(self):
        """
        ADD-020:
        Un SECONDARY vigente no puede iniciar ADD
        cuando no existe un PRIMARY vigente.
        """

        GuardianRelationship.objects.filter(
            pk=self.guardianship.pk,
        ).update(
            status=RelationshipStatus.REVOKED,
            revoked_by=self.secondary,
            revoked_at=timezone.now(),
        )

        with self.assertRaises(
            AdultAddContextError
        ):
            self.execute_add(
                actor_id=self.secondary.pk,
            )

        self.assertEqual(
            AdultContactRequest.objects.count(),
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
