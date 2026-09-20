"""M4.5.15: transiciones sobre autorizaciones adulto-menor, con PostgreSQL."""

import uuid
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest.mock import patch

from django.db import connections
from django.test import TransactionTestCase
from django.utils import timezone

from modules.audit.models import AuditEvent
from modules.contacts.adult_add_decision_services import (
    decide_adult_contact_guardian,
    decide_adult_contact_invitation,
)
from modules.contacts.adult_intervention_services import (
    AdultInterventionConflict,
    AdultInterventionDenied,
    decide_adult_contact_intervention,
    request_adult_contact_reactivate,
    request_adult_contact_revoke,
    suspend_adult_contact,
)
from modules.contacts.adult_models import (
    AdultCommunicationRestriction,
    AdultContactApproval,
    AdultContactOperation,
    AdultContactRelationship,
    AdultContactRequest,
    AdultContactSuspension,
)
from modules.contacts.tests.test_adult_add_decisions import _AddDecisionFixture
from modules.families.models import RelationshipStatus
from modules.contacts.adult_operation_services import AdultOperationConflictError, AdultOperationReplayDeniedError


class AdultInterventionTests(_AddDecisionFixture, TransactionTestCase):
    def setUp(self):
        super().setUp()
        self.guardian(self.primary)
        self.invitation()
        self.guardian(self.secondary)
        self.relationship = AdultContactRelationship.objects.get(source_request_id=self.request_id)

    def scope(self, *, operation_id=None, actor=None):
        return {
            "operation_id": operation_id or uuid.uuid4(),
            "relationship_id": self.relationship.pk,
            "actor_id": (actor or self.primary).pk,
            "child_id": self.child.pk,
            "adult_id": self.invitee.pk,
        }

    def suspend(self, **kwargs):
        return suspend_adult_contact(**self.scope(**kwargs))

    def revoke(self, **kwargs):
        return request_adult_contact_revoke(**self.scope(**kwargs))

    def reactivate(self, **kwargs):
        return request_adult_contact_reactivate(**self.scope(**kwargs))

    def decision(self, request_id, actor, decision="APPROVED", operation_id=None):
        return decide_adult_contact_intervention(
            operation_id=operation_id or uuid.uuid4(), request_id=request_id,
            actor_id=actor.pk, child_id=self.child.pk, adult_id=self.invitee.pk,
            decision=decision,
        )

    def test_int_001_first_suspension_creates_single_episode(self):
        episode_id, replayed = self.suspend()
        self.assertFalse(replayed)
        self.assertEqual(AdultContactSuspension.objects.get(pk=episode_id).resolution, None)
        self.relationship.refresh_from_db()
        self.assertEqual(self.relationship.status, "SUSPENDED")
        self.assertEqual(AdultContactSuspension.objects.filter(resolved_at__isnull=True).count(), 1)
        self.assertEqual(AuditEvent.objects.filter(event_type="adult_contact.suspended").count(), 1)

    def test_int_002_new_suspension_keeps_episode_and_is_audited(self):
        first, _ = self.suspend()
        second, replayed = self.suspend(actor=self.secondary)
        self.assertEqual(first, second)
        self.assertFalse(replayed)
        self.assertEqual(AdultContactSuspension.objects.count(), 1)
        self.assertEqual(AuditEvent.objects.filter(event_type="adult_contact.suspended").count(), 2)

    def test_int_003_old_retry_does_not_invalidate_pending_reactivation(self):
        operation = uuid.uuid4()
        episode, _ = self.suspend(operation_id=operation)
        pending, _ = self.reactivate()
        self.assertEqual(self.suspend(operation_id=operation), (episode, True))
        self.assertEqual(AdultContactRequest.objects.get(pk=pending).status, "PENDING")
        self.assertEqual(AuditEvent.objects.filter(event_type="adult_contact.suspended").count(), 1)

    def test_int_004_new_suspension_invalidates_pending_reactivation(self):
        episode, _ = self.suspend()
        pending, _ = self.reactivate()
        second, _ = self.suspend(actor=self.secondary)
        self.assertEqual(episode, second)
        self.assertEqual(AdultContactRequest.objects.get(pk=pending).status, "CANCELLED")
        self.assertIsNotNone(AdultContactRequest.objects.get(pk=pending).resolved_at)
        self.assertEqual(AdultContactSuspension.objects.filter(resolved_at__isnull=True).count(), 1)
        with self.assertRaises(AdultInterventionConflict):
            self.decision(pending, self.primary)

    def test_int_005_reactivation_needs_both_tutors(self):
        self.suspend()
        pending, _ = self.reactivate()
        self.decision(pending, self.primary)
        self.relationship.refresh_from_db()
        self.assertEqual(self.relationship.status, "SUSPENDED")
        self.decision(pending, self.secondary)
        self.relationship.refresh_from_db()
        self.assertEqual(self.relationship.status, "ACTIVE")
        self.assertEqual(AdultContactRequest.objects.get(pk=pending).status, "APPROVED")
        self.assertEqual(AdultContactSuspension.objects.get(relationship=self.relationship).resolution, "REACTIVATED")

    def test_int_006_reactivation_rejection_leaves_suspended(self):
        self.suspend()
        pending, _ = self.reactivate()
        self.decision(pending, self.secondary, "REJECTED")
        self.assertEqual(AdultContactRequest.objects.get(pk=pending).status, "REJECTED")
        self.relationship.refresh_from_db()
        self.assertEqual(self.relationship.status, "SUSPENDED")
        self.assertTrue(AdultContactSuspension.objects.filter(resolved_at__isnull=True).exists())

    def test_int_007_revoke_request_suspends_immediately(self):
        pending, replayed = self.revoke()
        self.assertFalse(replayed)
        self.relationship.refresh_from_db()
        self.assertEqual(self.relationship.status, "SUSPENDED")
        self.assertEqual(AdultContactRequest.objects.get(pk=pending).operation, "REVOKE")
        self.assertEqual(AdultContactSuspension.objects.get(relationship=self.relationship).reason, "REVOKE_REQUEST")

    def test_int_008_revoke_bilaterally_creates_persistent_restriction(self):
        pending, _ = self.revoke()
        self.decision(pending, self.primary)
        self.relationship.refresh_from_db()
        self.assertEqual(self.relationship.status, "SUSPENDED")
        self.decision(pending, self.secondary)
        self.relationship.refresh_from_db()
        self.assertEqual(self.relationship.status, "REVOKED")
        self.assertIsNotNone(self.relationship.revoked_at)
        self.assertEqual(AdultContactSuspension.objects.get(relationship=self.relationship).resolution, "REVOKED")
        restriction = AdultCommunicationRestriction.objects.get(child=self.child, adult=self.invitee)
        self.assertIsNone(restriction.resolved_at)
        self.assertEqual(restriction.source_relationship_id, self.relationship.pk)
        self.assertEqual(AdultContactRequest.objects.get(pk=pending).status, "APPROVED")

    def test_int_009_revoke_rejection_leaves_suspended(self):
        pending, _ = self.revoke()
        self.decision(pending, self.primary, "REJECTED")
        self.relationship.refresh_from_db()
        self.assertEqual(self.relationship.status, "SUSPENDED")
        self.assertFalse(AdultCommunicationRestriction.objects.exists())

    def test_int_010_incompatible_pending_requests_are_blocked(self):
        self.suspend()
        self.revoke()
        with self.assertRaises(AdultInterventionConflict):
            self.reactivate()
        with self.assertRaises(AdultInterventionConflict):
            self.revoke()

    def test_int_011_revoked_guardian_cannot_decide_or_replay(self):
        self.suspend()
        pending, _ = self.reactivate()
        operation = uuid.uuid4()
        self.decision(pending, self.secondary, operation_id=operation)
        self.secondary_rel.status = RelationshipStatus.REVOKED
        self.secondary_rel.revoked_by = self.primary
        self.secondary_rel.revoked_at = timezone.now()
        self.secondary_rel.save(update_fields=["status", "revoked_by", "revoked_at"])
        with self.assertRaises(AdultOperationReplayDeniedError):
            self.decision(pending, self.secondary, operation_id=operation)
        with self.assertRaises(AdultInterventionDenied):
            self.decision(pending, self.secondary)
        self.decision(pending, self.primary)
        self.relationship.refresh_from_db()
        self.assertEqual(self.relationship.status, "SUSPENDED")

    def test_int_012_audit_failure_rolls_back_suspension(self):
        op = uuid.uuid4()
        with patch(
            "modules.contacts.adult_intervention_services.record_audit_event",
            side_effect=RuntimeError("audit unavailable"),
        ):
            with self.assertRaisesRegex(RuntimeError, "audit unavailable"):
                self.suspend(operation_id=op)
        self.relationship.refresh_from_db()
        self.assertEqual(self.relationship.status, "ACTIVE")
        self.assertFalse(AdultContactSuspension.objects.exists())
        self.assertFalse(AdultContactOperation.objects.filter(pk=op).exists())

    def test_int_013_uuid_conflict_and_replay(self):
        operation = uuid.uuid4()
        episode, replayed = self.suspend(operation_id=operation)
        self.assertFalse(replayed)
        self.assertEqual(self.suspend(operation_id=operation), (episode, True))
        with self.assertRaises(AdultOperationConflictError):
            self.revoke(operation_id=operation)
        self.assertEqual(AdultContactSuspension.objects.count(), 1)

    def test_int_014_reactivate_after_revocation_is_forbidden(self):
        pending, _ = self.revoke()
        self.decision(pending, self.primary)
        self.decision(pending, self.secondary)
        with self.assertRaises(AdultInterventionConflict):
            self.reactivate()
        with self.assertRaises(AdultInterventionConflict):
            self.suspend()

    def test_int_015_second_approval_audit_failure_rolls_back_revoke(self):
        pending, _ = self.revoke()
        self.decision(pending, self.primary)
        op = uuid.uuid4()
        with patch(
            "modules.contacts.adult_intervention_services.record_audit_event",
            side_effect=RuntimeError("audit unavailable"),
        ):
            with self.assertRaisesRegex(RuntimeError, "audit unavailable"):
                self.decision(pending, self.secondary, operation_id=op)
        self.relationship.refresh_from_db()
        self.assertEqual(self.relationship.status, "SUSPENDED")
        self.assertFalse(AdultCommunicationRestriction.objects.exists())
        self.assertEqual(AdultContactRequest.objects.get(pk=pending).status, "PENDING")
        self.assertFalse(AdultContactOperation.objects.filter(pk=op).exists())
        self.assertEqual(AdultContactApproval.objects.filter(request_id=pending).count(), 1)


class AdultInterventionConcurrencyTests(_AddDecisionFixture, TransactionTestCase):
    def setUp(self):
        super().setUp()
        self.guardian(self.primary)
        self.invitation()
        self.guardian(self.secondary)
        self.relationship = AdultContactRelationship.objects.get(source_request_id=self.request_id)

    def _worker(self, barrier, operation_id):
        connections.close_all()
        try:
            barrier.wait(timeout=10)
            return suspend_adult_contact(
                operation_id=operation_id, relationship_id=self.relationship.pk,
                actor_id=self.primary.pk, child_id=self.child.pk, adult_id=self.invitee.pk,
            )
        finally:
            connections.close_all()

    def test_int_conc_001_two_suspensions_share_one_episode(self):
        barrier = Barrier(2)
        with ThreadPoolExecutor(max_workers=2) as pool:
            first = pool.submit(self._worker, barrier, uuid.uuid4())
            second = pool.submit(self._worker, barrier, uuid.uuid4())
            first_result = first.result(timeout=30)
            second_result = second.result(timeout=30)
        self.assertEqual(first_result[0], second_result[0])
        self.assertEqual(AdultContactSuspension.objects.count(), 1)
        self.assertEqual(AuditEvent.objects.filter(event_type="adult_contact.suspended").count(), 2)
