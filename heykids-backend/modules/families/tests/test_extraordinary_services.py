"""M4.5.16B: pruebas funcionales y transaccionales sobre PostgreSQL."""
import uuid
from datetime import timedelta
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest.mock import patch

from django.db import connections
from django.test import TransactionTestCase
from django.utils import timezone

from modules.accounts.services import register_adult
from modules.audit.models import AuditEvent
from modules.contacts.adult_models import (
    AdultContactRelationship, AdultContactRequest, AdultContactRequestOperation,
    AdultContactRequestStatus, AdultInvitationDecision, AdultContactSuspension,
    AdultContactRelationshipStatus, AdultContactSuspensionReason,
)
from modules.families.authorization import family_authorization_transaction
from modules.families.extraordinary_services import (
    revoke_guardian_extraordinarily, child_has_ordinary_communication_eligibility,
    ExtraordinaryRevocationConflict, ExtraordinaryRevocationDenied,
)
from modules.families.models import (
    FamilyMembership, GuardianRelationship, GuardianRole,
    RelationshipStatus, GuardianReplacementGrace, GuardianGraceStatus,
    FamilyExtraordinaryRevocation,
)
from modules.families.services import (
    create_family, create_child_in_family,
    create_guardian_invitation, accept_guardian_invitation,
)


class ExtraordinaryGuardianTests(TransactionTestCase):
    def setUp(self):
        password = "StrongPass-8472!x"
        self.primary = register_adult(
            email="extra.primary@example.com", alias="extra.primary", password=password,
        )
        self.secondary = register_adult(
            email="extra.secondary@example.com", alias="extra.secondary", password=password,
        )
        self.family = create_family(creator=self.primary, name="Extra test family")
        self.child = create_child_in_family(
            family=self.family, actor=self.primary, alias="extra.child",
            birth_date=timezone.now().date() - timedelta(days=3650), pin="482731",
        )
        FamilyMembership.objects.create(family=self.family, user=self.secondary)
        self.primary_rel = GuardianRelationship.objects.get(
            family=self.family, child=self.child, guardian=self.primary,
        )
        self.secondary_rel = GuardianRelationship.objects.create(
            family=self.family, child=self.child, guardian=self.secondary,
            role=GuardianRole.SECONDARY, created_by=self.primary,
        )

    def revoke(self, target=None, actor=None, operation_id=None):
        return revoke_guardian_extraordinarily(
            operation_id=operation_id or uuid.uuid4(), family_id=self.family.pk,
            child_id=self.child.pk, actor_id=(actor or self.primary).pk,
            target_relationship_id=(target or self.secondary_rel).pk,
        )

    def add_secondary(self, alias):
        user = register_adult(email=f"{alias}@example.com", alias=alias, password="StrongPass-8472!x")
        FamilyMembership.objects.create(family=self.family, user=user)
        rel = GuardianRelationship.objects.create(
            family=self.family, guardian=user, child=self.child,
            role=GuardianRole.SECONDARY, created_by=self.primary,
        )
        return user, rel

    def test_extr_001_revocation_creates_one_grace(self):
        op, replay = self.revoke()
        self.assertFalse(replay)
        self.assertEqual(FamilyExtraordinaryRevocation.objects.get(pk=op).revoked_relationship_id, self.secondary_rel.pk)
        self.secondary_rel.refresh_from_db()
        self.assertEqual(self.secondary_rel.status, RelationshipStatus.REVOKED)
        grace = GuardianReplacementGrace.objects.get(child=self.child)
        self.assertEqual(grace.expires_at - grace.started_at, timedelta(days=7))
        self.assertEqual(grace.status, GuardianGraceStatus.ACTIVE)
        with family_authorization_transaction():
            self.assertTrue(child_has_ordinary_communication_eligibility(
                family_id=self.family.pk, child_id=self.child.pk,
            ))
        self.assertEqual(AuditEvent.objects.filter(operation_id=op, event_type="family.guardian_extraordinarily_revoked").count(), 1)

    def test_extr_002_identical_uuid_replay_is_effect_free(self):
        operation_id = uuid.uuid4()
        first = self.revoke(operation_id=operation_id)
        second = self.revoke(operation_id=operation_id)
        self.assertEqual(first, (operation_id, False))
        self.assertEqual(second, (operation_id, True))
        self.assertEqual(GuardianReplacementGrace.objects.count(), 1)
        self.assertEqual(FamilyExtraordinaryRevocation.objects.count(), 1)
        self.assertEqual(AuditEvent.objects.filter(operation_id=operation_id).count(), 1)

    def test_extr_003_new_uuid_cannot_revoke_historical_target(self):
        self.revoke()
        with self.assertRaises(ExtraordinaryRevocationDenied):
            self.revoke()
        self.assertEqual(GuardianReplacementGrace.objects.count(), 1)

    def test_extr_004_primary_revocation_promotes_oldest_secondary(self):
        _, newer = self.add_secondary("extra.newer")
        operation_id, _ = self.revoke(target=self.primary_rel, actor=self.secondary)
        self.primary_rel.refresh_from_db()
        self.secondary_rel.refresh_from_db()
        newer.refresh_from_db()
        self.assertEqual(self.primary_rel.status, RelationshipStatus.REVOKED)
        self.assertEqual(self.secondary_rel.role, GuardianRole.PRIMARY)
        self.assertEqual(newer.role, GuardianRole.SECONDARY)
        self.assertFalse(GuardianReplacementGrace.objects.exists())
        self.assertEqual(FamilyExtraordinaryRevocation.objects.get(pk=operation_id).promoted_relationship_id, self.secondary_rel.pk)

    def test_extr_005_secondary_revokes_primary_and_receives_grace(self):
        self.revoke(target=self.primary_rel, actor=self.secondary)
        self.secondary_rel.refresh_from_db()
        self.assertEqual(self.secondary_rel.role, GuardianRole.PRIMARY)
        self.assertEqual(GuardianReplacementGrace.objects.filter(child=self.child).count(), 1)

    def test_extr_006_exhausted_grace_cannot_restart(self):
        self.revoke()
        _, replacement = self.add_secondary("extra.replacement")
        future = timezone.now() + timedelta(days=8)
        with patch("modules.families.extraordinary_services.timezone.now", return_value=future):
            self.revoke(target=replacement)
        self.assertEqual(GuardianReplacementGrace.objects.count(), 1)
        self.assertEqual(GuardianReplacementGrace.objects.get().status, GuardianGraceStatus.EXPIRED)
        with family_authorization_transaction():
            self.assertFalse(child_has_ordinary_communication_eligibility(
                family_id=self.family.pk, child_id=self.child.pk, now=future,
            ))

    def test_extr_007_audit_error_rolls_back_all_effects(self):
        with patch("modules.families.extraordinary_services.record_audit_event", side_effect=RuntimeError("audit unavailable")):
            with self.assertRaisesRegex(RuntimeError, "audit unavailable"):
                self.revoke()
        self.secondary_rel.refresh_from_db()
        self.assertEqual(self.secondary_rel.status, RelationshipStatus.ACTIVE)
        self.assertFalse(GuardianReplacementGrace.objects.exists())
        self.assertFalse(FamilyExtraordinaryRevocation.objects.exists())

    def test_extr_008_parallel_contact_suspended_in_same_commit(self):
        source = AdultContactRequest.objects.create(
            family=self.family, child=self.child, adult=self.secondary,
            requested_by=self.primary, operation=AdultContactRequestOperation.ADD,
            status=AdultContactRequestStatus.APPROVED,
            resolved_at=timezone.now(), adult_decision=AdultInvitationDecision.ACCEPTED,
            adult_decided_at=timezone.now(),
        )
        rel = AdultContactRelationship.objects.create(
            child=self.child, adult=self.secondary, source_request=source,
        )
        self.revoke()
        rel.refresh_from_db()
        self.assertEqual(rel.status, AdultContactRelationshipStatus.SUSPENDED)
        self.assertEqual(AdultContactSuspension.objects.get(relationship=rel).reason, AdultContactSuspensionReason.GUARDIAN_REVOCATION)

    def test_extr_009_wrong_actor_and_same_actor_are_denied(self):
        with self.assertRaises(ExtraordinaryRevocationDenied):
            self.revoke(target=self.primary_rel, actor=self.primary)
        outsider = register_adult(
            email="extra.outsider@example.com", alias="extra.outsider", password="StrongPass-8472!x",
        )
        with self.assertRaises(ExtraordinaryRevocationDenied):
            self.revoke(actor=outsider)
        self.assertFalse(FamilyExtraordinaryRevocation.objects.exists())

    def test_extr_010_uuid_conflict_is_rejected(self):
        operation_id = uuid.uuid4()
        self.revoke(operation_id=operation_id)
        with self.assertRaises(ExtraordinaryRevocationConflict):
            self.revoke(target=self.primary_rel, operation_id=operation_id)

    def test_extr_011_replay_requires_current_guardianship(self):
        operation_id = uuid.uuid4()
        self.revoke(operation_id=operation_id)
        self.primary_rel.status = RelationshipStatus.REVOKED
        self.primary_rel.revoked_by = self.primary
        self.primary_rel.revoked_at = timezone.now()
        self.primary_rel.save(update_fields=["status", "revoked_by", "revoked_at", "updated_at"])
        with self.assertRaises(ExtraordinaryRevocationDenied):
            self.revoke(operation_id=operation_id)

    def test_extr_012_grace_resolves_on_accepted_replacement(self):
        self.revoke()
        invitee = register_adult(
            email="extra.invitee@example.com", alias="extra.invitee", password="StrongPass-8472!x",
        )
        invitation = create_guardian_invitation(
            family=self.family, child=self.child, actor=self.primary,
            invitee_email=invitee.email,
        )
        accept_guardian_invitation(invitation=invitation, actor=invitee)
        grace = GuardianReplacementGrace.objects.get(child=self.child)
        self.assertEqual(grace.status, GuardianGraceStatus.RESOLVED)
        self.assertIsNotNone(grace.resolved_at)
        self.assertEqual(GuardianReplacementGrace.objects.count(), 1)

    def test_extr_013_no_grace_for_initial_single_primary(self):
        self.secondary_rel.status = RelationshipStatus.REVOKED
        self.secondary_rel.revoked_by = self.primary
        self.secondary_rel.revoked_at = timezone.now()
        self.secondary_rel.save(update_fields=["status", "revoked_by", "revoked_at", "updated_at"])
        with family_authorization_transaction():
            self.assertFalse(child_has_ordinary_communication_eligibility(
                family_id=self.family.pk, child_id=self.child.pk,
            ))
        self.assertFalse(GuardianReplacementGrace.objects.exists())

    def test_extr_conc_001_same_uuid_is_single_intervention(self):
        operation_id = uuid.uuid4()
        barrier = Barrier(2)
        args = (operation_id, self.family.pk, self.child.pk, self.primary.pk, self.secondary_rel.pk)

        def worker():
            connections.close_all()
            try:
                barrier.wait(timeout=10)
                return revoke_guardian_extraordinarily(
                    operation_id=args[0], family_id=args[1], child_id=args[2],
                    actor_id=args[3], target_relationship_id=args[4],
                )
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            fs = [pool.submit(worker) for _ in range(2)]
            results = [f.result(timeout=30) for f in fs]
        self.assertEqual(sorted(r[1] for r in results), [False, True])
        self.assertEqual(FamilyExtraordinaryRevocation.objects.count(), 1)
        self.assertEqual(GuardianReplacementGrace.objects.count(), 1)

    def test_extr_014_grace_expires_at_exact_boundary(self):
        self.revoke()
        grace = GuardianReplacementGrace.objects.get(child=self.child)
        with family_authorization_transaction():
            self.assertTrue(child_has_ordinary_communication_eligibility(
                family_id=self.family.pk, child_id=self.child.pk,
                now=grace.expires_at - timedelta(microseconds=1),
            ))
            self.assertFalse(child_has_ordinary_communication_eligibility(
                family_id=self.family.pk, child_id=self.child.pk,
                now=grace.expires_at,
            ))

    def test_extr_015_grace_duration_cannot_be_modified_in_database(self):
        from django.db import IntegrityError, transaction
        self.revoke()
        grace = GuardianReplacementGrace.objects.get(child=self.child)
        original_expiration = grace.expires_at
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                GuardianReplacementGrace.objects.filter(pk=grace.pk).update(
                    expires_at=original_expiration + timedelta(days=1),
                )
        grace.refresh_from_db()
        self.assertEqual(grace.expires_at, original_expiration)

    def test_extr_conc_002_different_uuids_cannot_revoke_same_target_twice(self):
        barrier = Barrier(2)
        family_id, child_id = self.family.pk, self.child.pk
        actor_id, target_id = self.primary.pk, self.secondary_rel.pk

        def worker():
            connections.close_all()
            try:
                barrier.wait(timeout=10)
                try:
                    return revoke_guardian_extraordinarily(
                        operation_id=uuid.uuid4(), family_id=family_id,
                        child_id=child_id, actor_id=actor_id,
                        target_relationship_id=target_id,
                    )
                except ExtraordinaryRevocationDenied:
                    return "DENIED"
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(worker) for _ in range(2)]
            outcomes = [f.result(timeout=30) for f in futures]
        self.assertEqual(sum(result == "DENIED" for result in outcomes), 1)
        self.assertEqual(FamilyExtraordinaryRevocation.objects.count(), 1)
        self.assertEqual(GuardianReplacementGrace.objects.count(), 1)
