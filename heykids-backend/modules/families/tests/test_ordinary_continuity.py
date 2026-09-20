"""M4.5.16B4: los retiros ordinarios conservan doble tutela real.

No confundir la cantidad de membresías con la de tutores elegibles. La
revocación extraordinaria tiene su propio contrato de concesión de gracia.
"""

from datetime import timedelta

from django.test import TestCase
from django.utils import timezone

from modules.accounts.services import register_adult
from modules.families.exceptions import GuardianMinimumRequiredError
from modules.families.models import (
    FamilyMembership, GuardianRelationship, GuardianRole,
    MembershipStatus, RelationshipStatus, GuardianReplacementGrace,
)
from modules.families.services import (
    create_family, create_child_in_family, leave_family, revoke_secondary_guardian,
)


class OrdinaryContinuityTests(TestCase):
    def setUp(self):
        self.primary = self.adult("ordinary.primary")
        self.departing = self.adult("ordinary.departing")
        self.family = create_family(creator=self.primary, name="Ordinary continuity")
        self.child = self.child_profile("ordinary.child")
        self.departing_membership = FamilyMembership.objects.create(
            family=self.family, user=self.departing,
            status=MembershipStatus.ACTIVE,
        )
        self.departing_rel = GuardianRelationship.objects.create(
            family=self.family, child=self.child, guardian=self.departing,
            role=GuardianRole.SECONDARY, status=RelationshipStatus.ACTIVE,
            created_by=self.primary,
        )

    @staticmethod
    def adult(alias):
        return register_adult(
            alias=alias, email=f"{alias}@example.com", password="StrongPass-8472!x",
        )

    def child_profile(self, alias):
        return create_child_in_family(
            family=self.family, actor=self.primary, alias=alias,
            birth_date=timezone.now().date() - timedelta(days=3650), pin="482731",
        )

    def replacement(self, *, alias="ordinary.replacement", child=None, active=True, membership=True):
        guardian = self.adult(alias)
        member = FamilyMembership.objects.create(
            family=self.family, user=guardian,
            status=MembershipStatus.ACTIVE if membership else MembershipStatus.REMOVED,
        )
        relation = GuardianRelationship.objects.create(
            family=self.family, child=child or self.child,
            guardian=guardian, role=GuardianRole.SECONDARY,
            status=RelationshipStatus.ACTIVE, created_by=self.primary,
        )
        if not active:
            guardian.is_active = False
            guardian.save(update_fields=["is_active", "updated_at"])
        return guardian, member, relation

    def test_ord_001_leave_cannot_reduce_two_to_one(self):
        with self.assertRaises(GuardianMinimumRequiredError):
            leave_family(family=self.family, actor=self.departing)
        self.departing_membership.refresh_from_db()
        self.departing_rel.refresh_from_db()
        self.assertEqual(self.departing_membership.status, MembershipStatus.ACTIVE)
        self.assertEqual(self.departing_rel.status, RelationshipStatus.ACTIVE)
        self.assertFalse(GuardianReplacementGrace.objects.exists())

    def test_ord_002_revoke_cannot_reduce_two_to_one(self):
        with self.assertRaises(GuardianMinimumRequiredError):
            revoke_secondary_guardian(
                family=self.family, child=self.child,
                relationship=self.departing_rel, actor=self.primary,
            )
        self.departing_rel.refresh_from_db()
        self.assertEqual(self.departing_rel.status, RelationshipStatus.ACTIVE)
        self.assertFalse(GuardianReplacementGrace.objects.exists())

    def test_ord_003_leave_with_valid_replacement(self):
        _, _, replacement = self.replacement()
        leave_family(family=self.family, actor=self.departing)
        self.departing_membership.refresh_from_db()
        self.departing_rel.refresh_from_db()
        replacement.refresh_from_db()
        self.assertEqual(self.departing_membership.status, MembershipStatus.REMOVED)
        self.assertEqual(self.departing_rel.status, RelationshipStatus.REVOKED)
        self.assertEqual(replacement.status, RelationshipStatus.ACTIVE)
        self.assertFalse(GuardianReplacementGrace.objects.exists())

    def test_ord_004_revoke_with_valid_replacement(self):
        _, _, replacement = self.replacement()
        revoke_secondary_guardian(
            family=self.family, child=self.child,
            relationship=self.departing_rel, actor=self.primary,
        )
        self.departing_rel.refresh_from_db()
        replacement.refresh_from_db()
        self.assertEqual(self.departing_rel.status, RelationshipStatus.REVOKED)
        self.assertEqual(replacement.status, RelationshipStatus.ACTIVE)
        self.assertFalse(GuardianReplacementGrace.objects.exists())

    def test_ord_005_leave_checks_all_children_before_mutating(self):
        another = self.child_profile("ordinary.secondchild")
        another_rel = GuardianRelationship.objects.create(
            family=self.family, child=another, guardian=self.departing,
            role=GuardianRole.SECONDARY, created_by=self.primary,
        )
        self.replacement()  # El primer menor tiene tres tutores; el segundo, dos.
        with self.assertRaises(GuardianMinimumRequiredError):
            leave_family(family=self.family, actor=self.departing)
        self.departing_membership.refresh_from_db()
        self.departing_rel.refresh_from_db()
        another_rel.refresh_from_db()
        self.assertEqual(self.departing_membership.status, MembershipStatus.ACTIVE)
        self.assertEqual(self.departing_rel.status, RelationshipStatus.ACTIVE)
        self.assertEqual(another_rel.status, RelationshipStatus.ACTIVE)

    def test_ord_006_inactive_replacement_does_not_count(self):
        self.replacement(active=False)
        with self.assertRaises(GuardianMinimumRequiredError):
            revoke_secondary_guardian(
                family=self.family, child=self.child,
                relationship=self.departing_rel, actor=self.primary,
            )

    def test_ord_007_removed_replacement_membership_does_not_count(self):
        self.replacement(membership=False)
        with self.assertRaises(GuardianMinimumRequiredError):
            leave_family(family=self.family, actor=self.departing)

    def test_ord_008_second_child_with_valid_replacement_allows_leave(self):
        another = self.child_profile("ordinary.thirdchild")
        GuardianRelationship.objects.create(
            family=self.family, child=another, guardian=self.departing,
            role=GuardianRole.SECONDARY, created_by=self.primary,
        )
        self.replacement()
        self.replacement(alias="ordinary.replacement.two", child=another)
        leave_family(family=self.family, actor=self.departing)
        self.assertFalse(GuardianRelationship.objects.filter(
            family=self.family, guardian=self.departing,
            status=RelationshipStatus.ACTIVE,
        ).exists())
        self.assertFalse(GuardianReplacementGrace.objects.exists())
