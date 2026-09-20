"""ADD M4.5: decisiones e integridad de activacion (PostgreSQL real)."""

import uuid
from unittest.mock import patch
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from django.db import connections

from django.test import TransactionTestCase
from django.utils import timezone

from modules.accounts.models import User
from modules.audit.models import AuditEvent
from modules.contacts.adult_add_services import create_adult_contact_request
from modules.contacts.adult_add_decision_services import (
    AdultAddDecisionConflict,
    AdultAddDecisionContextError,
    AdultAddDecisionDenied,
    decide_adult_contact_guardian,
    decide_adult_contact_invitation,
)
from modules.contacts.adult_models import (
    AdultCommunicationRestriction,
    AdultContactApproval,
    AdultContactOperation,
    AdultContactRelationship,
    AdultContactRequest,
    AdultContactRequestStatus,
    AdultInvitationDecision,
)
from modules.contacts.adult_operation_services import (
    AdultOperationConflictError,
    AdultOperationReplayDeniedError,
)
from modules.families.models import (
    Family,
    FamilyMembership,
    GuardianRelationship,
    GuardianRole,
    RelationshipStatus,
)


class _AddDecisionFixture:
    def setUp(self):
        self.primary = User.objects.create_adult(
            email="decision.primary@example.com",
            alias="decision.primary",
            password="TestPassword123!",
        )
        self.secondary = User.objects.create_adult(
            email="decision.secondary@example.com",
            alias="decision.secondary",
            password="TestPassword123!",
        )
        self.invitee = User.objects.create_adult(
            email="decision.invitee@example.com",
            alias="decision.invitee",
            password="TestPassword123!",
        )
        self.child = User.objects.create_child(alias="decision.child")
        self.family = Family.objects.create(name="Decision test", created_by=self.primary)
        for user in (self.primary, self.secondary, self.child):
            FamilyMembership.objects.create(family=self.family, user=user)
        self.primary_rel = GuardianRelationship.objects.create(
            family=self.family, guardian=self.primary, child=self.child,
            role=GuardianRole.PRIMARY, created_by=self.primary,
        )
        self.secondary_rel = GuardianRelationship.objects.create(
            family=self.family, guardian=self.secondary, child=self.child,
            role=GuardianRole.SECONDARY, created_by=self.primary,
        )
        self.request_id, replayed = create_adult_contact_request(
            operation_id=uuid.uuid4(), actor_id=self.primary.pk,
            child_id=self.child.pk, adult_id=self.invitee.pk, family_id=self.family.pk,
        )
        self.assertFalse(replayed)

    def guardian(self, user, decision="APPROVED", operation_id=None):
        return decide_adult_contact_guardian(
            operation_id=operation_id or uuid.uuid4(),
            request_id=self.request_id, actor_id=user.pk,
            child_id=self.child.pk, adult_id=self.invitee.pk,
            decision=decision,
        )

    def invitation(self, decision="ACCEPTED", actor=None, operation_id=None):
        return decide_adult_contact_invitation(
            operation_id=operation_id or uuid.uuid4(),
            request_id=self.request_id,
            actor_id=(actor or self.invitee).pk,
            child_id=self.child.pk, adult_id=self.invitee.pk,
            decision=decision,
        )



class AdultAddDecisionTests(_AddDecisionFixture, TransactionTestCase):
    def test_add_dec_001_first_approval_remains_pending(self):
        self.assertEqual(self.guardian(self.primary), (self.request_id, False))
        approval = AdultContactApproval.objects.get(request_id=self.request_id)
        self.assertEqual(approval.guardian_role_at_decision, GuardianRole.PRIMARY)
        self.assertEqual(approval.guardian_relationship_id, self.primary_rel.pk)
        self.assertEqual(AdultContactRequest.objects.get(pk=self.request_id).status, "PENDING")
        self.assertFalse(AdultContactRelationship.objects.exists())

    def test_add_dec_002_invitation_alone_remains_pending(self):
        self.assertEqual(self.invitation(), (self.request_id, False))
        request = AdultContactRequest.objects.get(pk=self.request_id)
        self.assertEqual(request.adult_decision, "ACCEPTED")
        self.assertIsNotNone(request.adult_decided_at)
        self.assertEqual(request.status, "PENDING")
        self.assertFalse(AdultContactRelationship.objects.exists())

    def test_add_dec_003_three_independent_decisions_activate_once(self):
        self.guardian(self.primary)
        self.invitation()
        self.guardian(self.secondary)
        request = AdultContactRequest.objects.get(pk=self.request_id)
        self.assertEqual(request.status, "APPROVED")
        self.assertIsNotNone(request.resolved_at)
        rel = AdultContactRelationship.objects.get(source_request=request)
        self.assertEqual((rel.child_id, rel.adult_id, rel.status),
                         (self.child.pk, self.invitee.pk, "ACTIVE"))
        self.assertEqual(AdultContactApproval.objects.filter(request=request).count(), 2)
        self.assertEqual(AuditEvent.objects.filter(
            event_type="adult_contact.add_activated", resource_id=rel.pk
        ).count(), 1)

    def test_add_dec_004_guardian_rejection_is_terminal(self):
        self.guardian(self.secondary, "REJECTED")
        self.assertEqual(AdultContactRequest.objects.get(pk=self.request_id).status, "REJECTED")
        with self.assertRaises(AdultAddDecisionConflict):
            self.invitation()
        self.assertFalse(AdultContactRelationship.objects.exists())

    def test_add_dec_005_invitee_rejection_is_terminal(self):
        self.invitation("REJECTED")
        request = AdultContactRequest.objects.get(pk=self.request_id)
        self.assertEqual(request.status, "REJECTED")
        self.assertEqual(request.adult_decision, "REJECTED")
        with self.assertRaises(AdultAddDecisionConflict):
            self.guardian(self.primary)
        self.assertFalse(AdultContactRelationship.objects.exists())

    def test_add_dec_006_only_invitee_may_accept(self):
        with self.assertRaises(AdultAddDecisionDenied):
            self.invitation(actor=self.primary)
        self.assertEqual(
            AdultContactRequest.objects.get(pk=self.request_id).adult_decision, "PENDING"
        )

    def test_add_dec_007_membership_without_guardianship_cannot_approve(self):
        outsider = User.objects.create_adult(
            email="decision.member@example.com", alias="decision.member",
            password="TestPassword123!",
        )
        FamilyMembership.objects.create(family=self.family, user=outsider)
        with self.assertRaises(AdultAddDecisionDenied):
            self.guardian(outsider)
        self.assertEqual(AdultContactApproval.objects.count(), 0)

    def test_add_dec_008_same_uuid_replays_without_duplicate_effects(self):
        operation_id = uuid.uuid4()
        self.assertEqual(self.guardian(self.primary, operation_id=operation_id),
                         (self.request_id, False))
        self.assertEqual(self.guardian(self.primary, operation_id=operation_id),
                         (self.request_id, True))
        self.assertEqual(AdultContactApproval.objects.count(), 1)
        self.assertEqual(AuditEvent.objects.filter(operation_id=operation_id).count(), 1)

    def test_add_dec_009_uuid_with_different_decision_conflicts(self):
        operation_id = uuid.uuid4()
        self.guardian(self.primary, operation_id=operation_id)
        with self.assertRaises(AdultOperationConflictError):
            self.guardian(self.primary, "REJECTED", operation_id=operation_id)
        self.assertEqual(AdultContactApproval.objects.count(), 1)

    def test_add_dec_010_revoked_approval_does_not_activate(self):
        self.guardian(self.primary)
        self.guardian(self.secondary)
        GuardianRelationship.objects.filter(pk=self.secondary_rel.pk).update(
            status=RelationshipStatus.REVOKED, revoked_by=self.primary,
            revoked_at=timezone.now(),
        )
        self.invitation()
        self.assertEqual(AdultContactRequest.objects.get(pk=self.request_id).status, "PENDING")
        self.assertFalse(AdultContactRelationship.objects.exists())

    def test_add_dec_011_role_change_invalidates_old_approval(self):
        self.guardian(self.primary)
        self.primary_rel.role = GuardianRole.SECONDARY
        self.primary_rel.save(update_fields=["role"])
        other_primary = User.objects.create_adult(
            email="decision.newprimary@example.com", alias="decision.newprimary",
            password="TestPassword123!",
        )
        FamilyMembership.objects.create(family=self.family, user=other_primary)
        GuardianRelationship.objects.create(
            family=self.family, guardian=other_primary, child=self.child,
            role=GuardianRole.PRIMARY, created_by=other_primary,
        )
        self.guardian(self.secondary)
        self.invitation()
        self.assertEqual(AdultContactRequest.objects.get(pk=self.request_id).status, "PENDING")
        self.assertFalse(AdultContactRelationship.objects.exists())

    def test_add_dec_012_audit_failure_rolls_back_decision(self):
        operation_id = uuid.uuid4()
        with patch(
            "modules.contacts.adult_add_decision_services.record_audit_event",
            side_effect=RuntimeError("audit unavailable"),
        ):
            with self.assertRaisesRegex(RuntimeError, "audit unavailable"):
                self.guardian(self.primary, operation_id=operation_id)
        self.assertEqual(AdultContactApproval.objects.count(), 0)
        self.assertFalse(AdultContactOperation.objects.filter(pk=operation_id).exists())
        self.assertFalse(AuditEvent.objects.filter(operation_id=operation_id).exists())

    def test_add_dec_013_legacy_request_without_family_fails_closed(self):
        request = AdultContactRequest.objects.get(pk=self.request_id)
        request.family = None
        request.save(update_fields=["family"])
        with self.assertRaises(AdultAddDecisionContextError):
            self.guardian(self.primary)
        with self.assertRaises(AdultAddDecisionContextError):
            self.invitation()
        self.assertFalse(AdultContactRelationship.objects.exists())

    def test_add_dec_014_open_persistent_restriction_blocks_activation(self):
        # Creamos una autorizacion historica revocada de la misma pareja.
        old_request = AdultContactRequest.objects.create(
            family=self.family, child=self.child, adult=self.invitee,
            requested_by=self.primary, operation="ADD", status="APPROVED",
            adult_decision="ACCEPTED", adult_decided_at=timezone.now(),
            resolved_at=timezone.now(),
        )
        old_rel = AdultContactRelationship.objects.create(
            child=self.child, adult=self.invitee, source_request=old_request,
            status="REVOKED", revoked_at=timezone.now(),
        )
        AdultCommunicationRestriction.objects.create(
            child=self.child, adult=self.invitee, source_relationship=old_rel,
        )
        self.guardian(self.primary)
        self.guardian(self.secondary)
        self.invitation()
        self.assertEqual(AdultContactRequest.objects.get(pk=self.request_id).status, "PENDING")
        self.assertFalse(AdultContactRelationship.objects.filter(status="ACTIVE").exists())

    def test_add_dec_015_second_uuid_cannot_repeat_guardian_decision(self):
        self.guardian(self.primary)
        with self.assertRaises(AdultAddDecisionConflict):
            self.guardian(self.primary)
        self.assertEqual(AdultContactApproval.objects.count(), 1)

    def test_add_dec_016_revoked_guardian_cannot_replay(self):
        operation_id = uuid.uuid4()
        self.guardian(self.secondary, operation_id=operation_id)
        GuardianRelationship.objects.filter(pk=self.secondary_rel.pk).update(
            status=RelationshipStatus.REVOKED, revoked_by=self.primary,
            revoked_at=timezone.now(),
        )
        with self.assertRaises(AdultOperationReplayDeniedError):
            self.guardian(self.secondary, operation_id=operation_id)


class AdultAddDecisionConcurrencyTests(_AddDecisionFixture, TransactionTestCase):
    def _worker(self, barrier, callback):
        connections.close_all()
        try:
            barrier.wait(timeout=10)
            return callback()
        finally:
            connections.close_all()

    def test_add_dec_conc_001_invitation_and_secondary_activate_once(self):
        self.guardian(self.primary)
        barrier = Barrier(2)
        with ThreadPoolExecutor(max_workers=2) as pool:
            guardian = pool.submit(
                self._worker, barrier,
                lambda: self.guardian(self.secondary),
            )
            adult = pool.submit(
                self._worker, barrier,
                lambda: self.invitation(),
            )
            self.assertEqual(guardian.result(timeout=30), (self.request_id, False))
            self.assertEqual(adult.result(timeout=30), (self.request_id, False))
        self.assertEqual(AdultContactRequest.objects.get(pk=self.request_id).status, "APPROVED")
        self.assertEqual(AdultContactRelationship.objects.filter(
            source_request_id=self.request_id, status="ACTIVE"
        ).count(), 1)
        self.assertEqual(AuditEvent.objects.filter(
            event_type="adult_contact.add_activated"
        ).count(), 1)

    def test_add_dec_conc_002_both_guardians_activate_once_after_acceptance(self):
        self.invitation()
        barrier = Barrier(2)
        with ThreadPoolExecutor(max_workers=2) as pool:
            first = pool.submit(
                self._worker, barrier,
                lambda: self.guardian(self.primary),
            )
            second = pool.submit(
                self._worker, barrier,
                lambda: self.guardian(self.secondary),
            )
            self.assertEqual(first.result(timeout=30), (self.request_id, False))
            self.assertEqual(second.result(timeout=30), (self.request_id, False))
        self.assertEqual(AdultContactRequest.objects.get(pk=self.request_id).status, "APPROVED")
        self.assertEqual(AdultContactRelationship.objects.filter(
            source_request_id=self.request_id, status="ACTIVE"
        ).count(), 1)
        self.assertEqual(AuditEvent.objects.filter(
            event_type="adult_contact.add_activated"
        ).count(), 1)
