from datetime import timedelta

from django.test import TestCase
from django.utils import timezone

from modules.accounts.models import User
from modules.contacts.models import (
    ContactDiscoveryToken,
    ContactBlock,
    ContactApproval,
    ContactApprovalDecision,
    ContactBlockReason,
    ContactBlockStatus,
    ContactPair,
    ContactRelationship,
    ContactRelationshipStatus,
    ContactRequest,
    ContactRequestStatus,
    DiscoveryMethod,
    DiscoveryTokenStatus,
)
from modules.contacts.selectors import (
    get_child_from_discovery_token,
    get_discoverable_child_by_alias,
    list_blocks_for_child,
    list_contact_blocks_for_guardian,
    list_contact_relationships_for_guardian,
    list_contact_requests_for_guardian,
    list_pending_contact_approvals_for_guardian,
    list_contacts_for_child,
    list_received_contact_requests,
    list_sent_contact_requests,
    get_contact_approval_for_guardian,
)


from modules.families.models import (
    Family,
    FamilyMembership,
    FamilyStatus,
    GuardianRelationship,
    GuardianRole,
    MembershipStatus,
    RelationshipStatus as GuardianRelationshipStatus,
)

class DiscoveryAliasSelectorTests(TestCase):
    def setUp(self):
        self.child = User.objects.create_child(
            alias="kid.test",
        )
        self.adult = User.objects.create_adult(
            email="adult-selector@example.com",
            alias="adult.selector",
            password="SecurePassword123!",
        )

    def test_alias_001_returns_active_child_by_exact_alias(self):
        result = get_discoverable_child_by_alias(
            alias="kid.test",
        )

        self.assertEqual(result, self.child)

    def test_alias_002_normalizes_alias_before_lookup(self):
        result = get_discoverable_child_by_alias(
            alias="  KID.TEST  ",
        )

        self.assertEqual(result, self.child)

    def test_alias_003_returns_none_for_unknown_alias(self):
        result = get_discoverable_child_by_alias(
            alias="unknown.child",
        )

        self.assertIsNone(result)

    def test_alias_004_does_not_match_partial_alias(self):
        result = get_discoverable_child_by_alias(
            alias="kid",
        )

        self.assertIsNone(result)

    def test_alias_005_does_not_return_adult(self):
        result = get_discoverable_child_by_alias(
            alias="adult.selector",
        )

        self.assertIsNone(result)

    def test_alias_006_does_not_return_inactive_child(self):
        self.child.is_active = False
        self.child.save(
            update_fields=["is_active"],
        )

        result = get_discoverable_child_by_alias(
            alias="kid.test",
        )

        self.assertIsNone(result)

    def test_alias_007_empty_alias_returns_none(self):
        self.assertIsNone(
            get_discoverable_child_by_alias(alias="   ")
        )


class DiscoveryTokenSelectorTests(TestCase):
    def setUp(self):
        self.child = User.objects.create_child(
            alias="token.selector",
        )

    def create_token(
        self,
        *,
        token_hash="a" * 64,
        status=DiscoveryTokenStatus.ISSUED,
        expires_at=None,
    ):
        return ContactDiscoveryToken.objects.create(
            child=self.child,
            token_hash=token_hash,
            status=status,
            expires_at=(
                expires_at
                or timezone.now() + timedelta(minutes=10)
            ),
            revoked_at=(
                timezone.now()
                if status == DiscoveryTokenStatus.REVOKED
                else None
            ),
        )

    def test_token_001_returns_child_for_valid_issued_token(self):
        token = self.create_token()

        result = get_child_from_discovery_token(
            token_hash=token.token_hash,
        )

        self.assertEqual(result, self.child)

    def test_token_002_returns_none_for_unknown_hash(self):
        result = get_child_from_discovery_token(
            token_hash="b" * 64,
        )

        self.assertIsNone(result)

    def test_token_003_returns_none_for_expired_token(self):
        token = self.create_token(
            token_hash="c" * 64,
            expires_at=timezone.now() - timedelta(seconds=1),
        )

        result = get_child_from_discovery_token(
            token_hash=token.token_hash,
        )

        self.assertIsNone(result)

    def test_token_004_returns_none_for_revoked_token(self):
        token = self.create_token(
            token_hash="d" * 64,
            status=DiscoveryTokenStatus.REVOKED,
        )

        result = get_child_from_discovery_token(
            token_hash=token.token_hash,
        )

        self.assertIsNone(result)

    def test_token_005_returns_none_for_inactive_child(self):
        token = self.create_token(
            token_hash="e" * 64,
        )

        self.child.is_active = False
        self.child.save(
            update_fields=["is_active"],
        )

        result = get_child_from_discovery_token(
            token_hash=token.token_hash,
        )

        self.assertIsNone(result)

    def test_token_006_empty_hash_returns_none(self):
        self.assertIsNone(
            get_child_from_discovery_token(token_hash="")
        )

    def test_token_007_selector_does_not_consume_token(self):
        token = self.create_token(
            token_hash="f" * 64,
        )

        result = get_child_from_discovery_token(
            token_hash=token.token_hash,
        )

        token.refresh_from_db()

        self.assertEqual(result, self.child)
        self.assertEqual(
            token.status,
            DiscoveryTokenStatus.ISSUED,
        )
        self.assertIsNone(token.used_by)
        self.assertIsNone(token.used_at)


class ContactRequestSelectorTests(TestCase):
    def setUp(self):
        self.child_a = User.objects.create_child(
            alias="request.selector.a",
        )
        self.child_b = User.objects.create_child(
            alias="request.selector.b",
        )
        self.child_c = User.objects.create_child(
            alias="request.selector.c",
        )

        self.pair_ab = self.create_pair(
            self.child_a,
            self.child_b,
        )
        self.pair_ac = self.create_pair(
            self.child_a,
            self.child_c,
        )

        self.sent_request = ContactRequest.objects.create(
            pair=self.pair_ab,
            requester=self.child_a,
            target=self.child_b,
            discovery_method=DiscoveryMethod.ALIAS,
        )

        self.received_request = ContactRequest.objects.create(
            pair=self.pair_ac,
            requester=self.child_c,
            target=self.child_a,
            discovery_method=DiscoveryMethod.ALIAS,
        )

    @staticmethod
    def create_pair(
        first: User,
        second: User,
    ) -> ContactPair:
        child_a, child_b = sorted(
            (first, second),
            key=lambda user: user.id,
        )

        return ContactPair.objects.create(
            child_a=child_a,
            child_b=child_b,
        )

    def test_requests_001_lists_only_requests_sent_by_child(self):
        result = list(
            list_sent_contact_requests(
                child=self.child_a,
            )
        )

        self.assertEqual(
            result,
            [self.sent_request],
        )

    def test_requests_002_lists_only_requests_received_by_child(self):
        result = list(
            list_received_contact_requests(
                child=self.child_a,
            )
        )

        self.assertEqual(
            result,
            [self.received_request],
        )

    def test_requests_003_sent_returns_none_for_inactive_child(self):
        self.child_a.is_active = False
        self.child_a.save(
            update_fields=["is_active"],
        )

        result = list_sent_contact_requests(
            child=self.child_a,
        )

        self.assertFalse(result.exists())

    def test_requests_004_received_returns_none_for_inactive_child(self):
        self.child_a.is_active = False
        self.child_a.save(
            update_fields=["is_active"],
        )

        result = list_received_contact_requests(
            child=self.child_a,
        )

        self.assertFalse(result.exists())


class ContactRelationshipSelectorTests(TestCase):
    def setUp(self):
        self.child_a = User.objects.create_child(
            alias="contact.selector.a",
        )
        self.child_b = User.objects.create_child(
            alias="contact.selector.b",
        )
        self.child_c = User.objects.create_child(
            alias="contact.selector.c",
        )
        self.adult = User.objects.create_adult(
            email="contact-selector@example.com",
            alias="contact.selector.adult",
            password="SecurePassword123!",
        )

        self.relationship_ab = self.create_relationship(
            self.child_a,
            self.child_b,
        )

        self.relationship_ac = self.create_relationship(
            self.child_a,
            self.child_c,
        )

    def create_relationship(
        self,
        first: User,
        second: User,
    ) -> ContactRelationship:
        child_a, child_b = sorted(
            (first, second),
            key=lambda user: user.id,
        )

        pair = ContactPair.objects.create(
            child_a=child_a,
            child_b=child_b,
        )

        request = ContactRequest.objects.create(
            pair=pair,
            requester=first,
            target=second,
            discovery_method=DiscoveryMethod.ALIAS,
            status=ContactRequestStatus.APPROVED,
            resolved_by=self.adult,
            resolved_at=timezone.now(),
        )

        return ContactRelationship.objects.create(
            pair=pair,
            source_request=request,
        )

    def test_contacts_001_lists_active_relationships_for_child(self):
        result = set(
            list_contacts_for_child(
                child=self.child_a,
            )
        )

        self.assertEqual(
            result,
            {
                self.relationship_ab,
                self.relationship_ac,
            },
        )

    def test_contacts_002_excludes_revoked_relationship(self):
        self.relationship_ac.status = (
            ContactRelationshipStatus.REVOKED
        )
        self.relationship_ac.revoked_by = self.adult
        self.relationship_ac.revoked_at = timezone.now()
        self.relationship_ac.save(
            update_fields=[
                "status",
                "revoked_by",
                "revoked_at",
                "updated_at",
            ]
        )

        result = list_contacts_for_child(
            child=self.child_a,
        )

        self.assertTrue(
            result.filter(
                pk=self.relationship_ab.pk,
            ).exists()
        )
        self.assertFalse(
            result.filter(
                pk=self.relationship_ac.pk,
            ).exists()
        )

    def test_contacts_003_active_block_does_not_hide_relationship(self):
        ContactBlock.objects.create(
            pair=self.relationship_ab.pair,
            origin_relationship=self.relationship_ab,
            blocker=self.child_a,
            blocked=self.child_b,
            reason=ContactBlockReason.UNCOMFORTABLE,
        )

        result = list_contacts_for_child(
            child=self.child_a,
        )

        self.assertTrue(
            result.filter(
                pk=self.relationship_ab.pk,
            ).exists()
        )

    def test_contacts_004_inactive_child_gets_no_relationships(self):
        self.child_a.is_active = False
        self.child_a.save(
            update_fields=["is_active"],
        )

        result = list_contacts_for_child(
            child=self.child_a,
        )

        self.assertFalse(result.exists())


class ContactBlockSelectorTests(TestCase):
    def setUp(self):
        self.child_a = User.objects.create_child(
            alias="block.selector.a",
        )
        self.child_b = User.objects.create_child(
            alias="block.selector.b",
        )
        self.child_c = User.objects.create_child(
            alias="block.selector.c",
        )
        self.adult = User.objects.create_adult(
            email="block-selector@example.com",
            alias="block.selector.adult",
            password="SecurePassword123!",
        )

        self.relationship_ab = self.create_relationship(
            self.child_a,
            self.child_b,
        )
        self.relationship_ac = self.create_relationship(
            self.child_a,
            self.child_c,
        )

        self.block_ab = ContactBlock.objects.create(
            pair=self.relationship_ab.pair,
            origin_relationship=self.relationship_ab,
            blocker=self.child_a,
            blocked=self.child_b,
        )

        self.block_ac = ContactBlock.objects.create(
            pair=self.relationship_ac.pair,
            origin_relationship=self.relationship_ac,
            blocker=self.child_a,
            blocked=self.child_c,
            status=ContactBlockStatus.RESOLVED,
            resolved_by=self.adult,
            resolved_at=timezone.now(),
        )

        self.reciprocal_block = ContactBlock.objects.create(
            pair=self.relationship_ab.pair,
            origin_relationship=self.relationship_ab,
            blocker=self.child_b,
            blocked=self.child_a,
        )

    def create_relationship(
        self,
        first: User,
        second: User,
    ) -> ContactRelationship:
        child_a, child_b = sorted(
            (first, second),
            key=lambda user: user.id,
        )

        pair = ContactPair.objects.create(
            child_a=child_a,
            child_b=child_b,
        )

        request = ContactRequest.objects.create(
            pair=pair,
            requester=first,
            target=second,
            discovery_method=DiscoveryMethod.ALIAS,
            status=ContactRequestStatus.APPROVED,
            resolved_by=self.adult,
            resolved_at=timezone.now(),
        )

        return ContactRelationship.objects.create(
            pair=pair,
            source_request=request,
        )

    def test_blocks_001_lists_active_and_resolved_blocks_created_by_child(self):
        result = set(
            list_blocks_for_child(
                child=self.child_a,
            )
        )

        self.assertEqual(
            result,
            {
                self.block_ab,
                self.block_ac,
            },
        )

    def test_blocks_002_does_not_expose_incoming_block(self):
        result = list_blocks_for_child(
            child=self.child_a,
        )

        self.assertFalse(
            result.filter(
                pk=self.reciprocal_block.pk,
            ).exists()
        )

    def test_blocks_003_inactive_child_gets_no_blocks(self):
        self.child_a.is_active = False
        self.child_a.save(
            update_fields=["is_active"],
        )

        result = list_blocks_for_child(
            child=self.child_a,
        )

        self.assertFalse(result.exists())


class PendingContactApprovalGuardianSelectorTests(TestCase):
    def setUp(self):
        self.primary = User.objects.create_adult(
            email="primary-approval@example.com",
            alias="primary.approval",
            password="SecurePassword123!",
        )
        self.secondary = User.objects.create_adult(
            email="secondary-approval@example.com",
            alias="secondary.approval",
            password="SecurePassword123!",
        )
        self.outsider = User.objects.create_adult(
            email="outsider-approval@example.com",
            alias="outsider.approval",
            password="SecurePassword123!",
        )

        self.child_a = User.objects.create_child(
            alias="approval.selector.a",
        )
        self.child_b = User.objects.create_child(
            alias="approval.selector.b",
        )

        self.family = Family.objects.create(
            name="Approval Selector Family",
            created_by=self.primary,
        )

        self.primary_membership = FamilyMembership.objects.create(
            family=self.family,
            user=self.primary,
        )
        self.secondary_membership = FamilyMembership.objects.create(
            family=self.family,
            user=self.secondary,
        )
        self.child_membership = FamilyMembership.objects.create(
            family=self.family,
            user=self.child_a,
        )

        self.primary_relationship = GuardianRelationship.objects.create(
            family=self.family,
            guardian=self.primary,
            child=self.child_a,
            role=GuardianRole.PRIMARY,
            created_by=self.primary,
        )

        self.secondary_relationship = GuardianRelationship.objects.create(
            family=self.family,
            guardian=self.secondary,
            child=self.child_a,
            role=GuardianRole.SECONDARY,
            created_by=self.primary,
        )

        child_a, child_b = sorted(
            (self.child_a, self.child_b),
            key=lambda user: user.id,
        )

        self.pair = ContactPair.objects.create(
            child_a=child_a,
            child_b=child_b,
        )

        self.contact_request = ContactRequest.objects.create(
            pair=self.pair,
            requester=self.child_a,
            target=self.child_b,
            discovery_method=DiscoveryMethod.ALIAS,
        )

        self.approval_a = ContactApproval.objects.create(
            contact_request=self.contact_request,
            child=self.child_a,
        )

        # Existe la approval de la contraparte, pero este guardian
        # no tiene autoridad sobre child_b.
        self.approval_b = ContactApproval.objects.create(
            contact_request=self.contact_request,
            child=self.child_b,
        )

    def test_guardian_001_primary_sees_pending_approval_for_own_child(self):
        result = list(
            list_pending_contact_approvals_for_guardian(
                guardian=self.primary,
            )
        )

        self.assertEqual(
            result,
            [self.approval_a],
        )

    def test_guardian_002_does_not_expose_other_child_side(self):
        result = (
            list_pending_contact_approvals_for_guardian(
                guardian=self.primary,
            )
        )

        self.assertFalse(
            result.filter(
                pk=self.approval_b.pk,
            ).exists()
        )

    def test_guardian_003_secondary_cannot_list_actionable_approvals(self):
        result = (
            list_pending_contact_approvals_for_guardian(
                guardian=self.secondary,
            )
        )

        self.assertFalse(result.exists())

    def test_guardian_004_unrelated_adult_gets_no_approvals(self):
        result = (
            list_pending_contact_approvals_for_guardian(
                guardian=self.outsider,
            )
        )

        self.assertFalse(result.exists())

    def test_guardian_005_inactive_guardian_gets_no_approvals(self):
        self.primary.is_active = False
        self.primary.save(
            update_fields=["is_active"],
        )

        result = (
            list_pending_contact_approvals_for_guardian(
                guardian=self.primary,
            )
        )

        self.assertFalse(result.exists())

    def test_guardian_006_archived_family_gets_no_approvals(self):
        self.family.status = FamilyStatus.ARCHIVED
        self.family.archived_by = self.primary
        self.family.archived_at = timezone.now()
        self.family.save(
            update_fields=[
                "status",
                "archived_by",
                "archived_at",
                "updated_at",
            ]
        )

        result = (
            list_pending_contact_approvals_for_guardian(
                guardian=self.primary,
            )
        )

        self.assertFalse(result.exists())

    def test_guardian_007_removed_guardian_membership_gets_no_approvals(self):
        self.primary_membership.status = MembershipStatus.REMOVED
        self.primary_membership.save(
            update_fields=[
                "status",
                "updated_at",
            ]
        )

        result = (
            list_pending_contact_approvals_for_guardian(
                guardian=self.primary,
            )
        )

        self.assertFalse(result.exists())

    def test_guardian_008_removed_child_membership_gets_no_approvals(self):
        self.child_membership.status = MembershipStatus.REMOVED
        self.child_membership.save(
            update_fields=[
                "status",
                "updated_at",
            ]
        )

        result = (
            list_pending_contact_approvals_for_guardian(
                guardian=self.primary,
            )
        )

        self.assertFalse(result.exists())

    def test_guardian_009_revoked_guardianship_gets_no_approvals(self):
        self.primary_relationship.status = (
            GuardianRelationshipStatus.REVOKED
        )
        self.primary_relationship.revoked_by = self.primary
        self.primary_relationship.revoked_at = timezone.now()
        self.primary_relationship.save(
            update_fields=[
                "status",
                "revoked_by",
                "revoked_at",
                "updated_at",
            ]
        )

        result = (
            list_pending_contact_approvals_for_guardian(
                guardian=self.primary,
            )
        )

        self.assertFalse(result.exists())

    def test_guardian_010_terminal_request_is_not_actionable(self):
        self.contact_request.status = ContactRequestStatus.CANCELLED
        self.contact_request.resolved_by = self.child_a
        self.contact_request.resolved_at = timezone.now()
        self.contact_request.save(
            update_fields=[
                "status",
                "resolved_by",
                "resolved_at",
                "updated_at",
            ]
        )

        result = (
            list_pending_contact_approvals_for_guardian(
                guardian=self.primary,
            )
        )

        self.assertFalse(result.exists())

    def test_guardian_011_inactive_child_approval_remains_visible(self):
        self.child_a.is_active = False
        self.child_a.save(
            update_fields=["is_active"],
        )

        result = (
            list_pending_contact_approvals_for_guardian(
                guardian=self.primary,
            )
        )

        self.assertTrue(
            result.filter(
                pk=self.approval_a.pk,
            ).exists()
        )

    def test_guardian_012_decided_approval_is_not_pending(self):
            self.approval_a.decision = (
                ContactApprovalDecision.APPROVED
            )
            self.approval_a.decided_by = self.primary
            self.approval_a.decided_at = timezone.now()
            self.approval_a.save(
                update_fields=[
                    "decision",
                    "decided_by",
                    "decided_at",
                    "updated_at",
                ]
            )

            result = (
                list_pending_contact_approvals_for_guardian(
                    guardian=self.primary,
                )
            )

            self.assertFalse(
                result.filter(
                    pk=self.approval_a.pk,
                ).exists()
            )

    def test_guardian_013_primary_can_resolve_approval_in_scope(self):
        result = get_contact_approval_for_guardian(
            guardian=self.primary,
            approval_id=self.approval_a.pk,
        )

        self.assertIsNotNone(result)
        self.assertEqual(result.pk, self.approval_a.pk)
        self.assertEqual(result.child_id, self.child_a.pk)

    def test_guardian_014_secondary_can_read_approval_in_scope(self):
        result = get_contact_approval_for_guardian(
            guardian=self.secondary,
            approval_id=self.approval_a.pk,
        )

        self.assertIsNotNone(result)
        self.assertEqual(result.pk, self.approval_a.pk)

    def test_guardian_015_does_not_expose_other_child_side(self):
        for guardian in (
            self.primary,
            self.secondary,
        ):
            with self.subTest(guardian=guardian.pk):
                result = get_contact_approval_for_guardian(
                    guardian=guardian,
                    approval_id=self.approval_b.pk,
                )

                self.assertIsNone(result)

    def test_guardian_016_unrelated_adult_cannot_resolve_approval(self):
        result = get_contact_approval_for_guardian(
            guardian=self.outsider,
            approval_id=self.approval_a.pk,
        )

        self.assertIsNone(result)

    def test_guardian_017_unknown_or_invalid_id_returns_none(self):
        from uuid import uuid4

        for approval_id in (
            uuid4(),
            "not-a-uuid",
            "",
            None,
        ):
            with self.subTest(approval_id=approval_id):
                result = get_contact_approval_for_guardian(
                    guardian=self.primary,
                    approval_id=approval_id,
                )

                self.assertIsNone(result)

    def test_guardian_018_revoked_relationship_removes_scope(self):
        self.primary_relationship.status = (
            GuardianRelationshipStatus.REVOKED
        )
        self.primary_relationship.revoked_by = self.primary
        self.primary_relationship.revoked_at = timezone.now()
        self.primary_relationship.save(
            update_fields=[
                "status",
                "revoked_by",
                "revoked_at",
                "updated_at",
            ]
        )

        result = get_contact_approval_for_guardian(
            guardian=self.primary,
            approval_id=self.approval_a.pk,
        )

        self.assertIsNone(result)

    def test_guardian_019_secondary_scope_does_not_make_it_actionable(self):
        visible = get_contact_approval_for_guardian(
            guardian=self.secondary,
            approval_id=self.approval_a.pk,
        )

        actionable = list_pending_contact_approvals_for_guardian(
            guardian=self.secondary,
        )

        self.assertIsNotNone(visible)
        self.assertFalse(
            actionable.filter(
                pk=self.approval_a.pk,
            ).exists()
        )

class ContactActivityGuardianSelectorTests(TestCase):
    def setUp(self):
        self.primary = User.objects.create_adult(
            email="activity-primary@example.com",
            alias="activity.primary",
            password="SecurePassword123!",
        )
        self.secondary = User.objects.create_adult(
            email="activity-secondary@example.com",
            alias="activity.secondary",
            password="SecurePassword123!",
        )
        self.outsider = User.objects.create_adult(
            email="activity-outsider@example.com",
            alias="activity.outsider",
            password="SecurePassword123!",
        )

        self.child = User.objects.create_child(
            alias="activity.child",
        )
        self.contact_one = User.objects.create_child(
            alias="activity.contact.one",
        )
        self.contact_two = User.objects.create_child(
            alias="activity.contact.two",
        )
        self.unrelated_child = User.objects.create_child(
            alias="activity.unrelated",
        )

        self.family = Family.objects.create(
            name="Activity Family",
            created_by=self.primary,
        )

        self.primary_membership = FamilyMembership.objects.create(
            family=self.family,
            user=self.primary,
        )
        self.secondary_membership = FamilyMembership.objects.create(
            family=self.family,
            user=self.secondary,
        )
        self.child_membership = FamilyMembership.objects.create(
            family=self.family,
            user=self.child,
        )

        self.primary_relationship = GuardianRelationship.objects.create(
            family=self.family,
            guardian=self.primary,
            child=self.child,
            role=GuardianRole.PRIMARY,
            created_by=self.primary,
        )

        self.secondary_relationship = GuardianRelationship.objects.create(
            family=self.family,
            guardian=self.secondary,
            child=self.child,
            role=GuardianRole.SECONDARY,
            created_by=self.primary,
        )

        self.relationship_one = self.create_contact_relationship(
            self.child,
            self.contact_one,
        )

        self.relationship_two = self.create_contact_relationship(
            self.child,
            self.contact_two,
        )

        self.relationship_two.status = (
            ContactRelationshipStatus.REVOKED
        )
        self.relationship_two.revoked_by = self.primary
        self.relationship_two.revoked_at = timezone.now()
        self.relationship_two.save(
            update_fields=[
                "status",
                "revoked_by",
                "revoked_at",
                "updated_at",
            ]
        )

        self.own_block = ContactBlock.objects.create(
            pair=self.relationship_one.pair,
            origin_relationship=self.relationship_one,
            blocker=self.child,
            blocked=self.contact_one,
            reason=ContactBlockReason.UNCOMFORTABLE,
        )

        self.incoming_block = ContactBlock.objects.create(
            pair=self.relationship_one.pair,
            origin_relationship=self.relationship_one,
            blocker=self.contact_one,
            blocked=self.child,
            reason=ContactBlockReason.OTHER,
        )

        self.unrelated_relationship = (
            self.create_contact_relationship(
                self.contact_one,
                self.unrelated_child,
            )
        )

    def create_contact_relationship(
        self,
        first: User,
        second: User,
    ) -> ContactRelationship:
        child_a, child_b = sorted(
            (first, second),
            key=lambda user: user.id,
        )

        pair = ContactPair.objects.create(
            child_a=child_a,
            child_b=child_b,
        )

        request = ContactRequest.objects.create(
            pair=pair,
            requester=first,
            target=second,
            discovery_method=DiscoveryMethod.ALIAS,
            status=ContactRequestStatus.APPROVED,
            resolved_by=self.primary,
            resolved_at=timezone.now(),
        )

        return ContactRelationship.objects.create(
            pair=pair,
            source_request=request,
        )

    def test_activity_001_primary_reads_child_contact_requests(self):
        result = list_contact_requests_for_guardian(
            guardian=self.primary,
            child=self.child,
        )

        self.assertEqual(
            result.count(),
            2,
        )

    def test_activity_002_secondary_reads_child_contact_requests(self):
        result = list_contact_requests_for_guardian(
            guardian=self.secondary,
            child=self.child,
        )

        self.assertEqual(
            result.count(),
            2,
        )

    def test_activity_003_outsider_cannot_read_requests(self):
        result = list_contact_requests_for_guardian(
            guardian=self.outsider,
            child=self.child,
        )

        self.assertFalse(result.exists())

    def test_activity_004_relationship_history_includes_active_and_revoked(self):
        result = list_contact_relationships_for_guardian(
            guardian=self.primary,
            child=self.child,
        )

        self.assertTrue(
            result.filter(
                pk=self.relationship_one.pk,
            ).exists()
        )
        self.assertTrue(
            result.filter(
                pk=self.relationship_two.pk,
            ).exists()
        )

    def test_activity_005_secondary_reads_relationship_history(self):
        result = list_contact_relationships_for_guardian(
            guardian=self.secondary,
            child=self.child,
        )

        self.assertEqual(
            result.count(),
            2,
        )

    def test_activity_006_unrelated_relationship_is_not_exposed(self):
        result = list_contact_relationships_for_guardian(
            guardian=self.primary,
            child=self.child,
        )

        self.assertFalse(
            result.filter(
                pk=self.unrelated_relationship.pk,
            ).exists()
        )

    def test_activity_007_primary_sees_blocks_created_by_own_child(self):
        result = list_contact_blocks_for_guardian(
            guardian=self.primary,
            child=self.child,
        )

        self.assertTrue(
            result.filter(
                pk=self.own_block.pk,
            ).exists()
        )

    def test_activity_008_secondary_sees_blocks_created_by_own_child(self):
        result = list_contact_blocks_for_guardian(
            guardian=self.secondary,
            child=self.child,
        )

        self.assertTrue(
            result.filter(
                pk=self.own_block.pk,
            ).exists()
        )

    def test_activity_009_incoming_block_reason_is_not_exposed(self):
        result = list_contact_blocks_for_guardian(
            guardian=self.primary,
            child=self.child,
        )

        self.assertFalse(
            result.filter(
                pk=self.incoming_block.pk,
            ).exists()
        )

    def test_activity_010_archived_family_removes_supervision_scope(self):
        self.family.status = FamilyStatus.ARCHIVED
        self.family.archived_by = self.primary
        self.family.archived_at = timezone.now()
        self.family.save(
            update_fields=[
                "status",
                "archived_by",
                "archived_at",
                "updated_at",
            ]
        )

        result = list_contact_relationships_for_guardian(
            guardian=self.primary,
            child=self.child,
        )

        self.assertFalse(result.exists())

    def test_activity_011_removed_guardian_membership_removes_scope(self):
        self.secondary_membership.status = MembershipStatus.REMOVED
        self.secondary_membership.save(
            update_fields=[
                "status",
                "updated_at",
            ]
        )

        result = list_contact_relationships_for_guardian(
            guardian=self.secondary,
            child=self.child,
        )

        self.assertFalse(result.exists())

    def test_activity_012_removed_child_membership_removes_scope(self):
        self.child_membership.status = MembershipStatus.REMOVED
        self.child_membership.save(
            update_fields=[
                "status",
                "updated_at",
            ]
        )

        result = list_contact_relationships_for_guardian(
            guardian=self.primary,
            child=self.child,
        )

        self.assertFalse(result.exists())

    def test_activity_013_revoked_guardianship_removes_scope(self):
        self.secondary_relationship.status = (
            GuardianRelationshipStatus.REVOKED
        )
        self.secondary_relationship.revoked_by = self.primary
        self.secondary_relationship.revoked_at = timezone.now()
        self.secondary_relationship.save(
            update_fields=[
                "status",
                "revoked_by",
                "revoked_at",
                "updated_at",
            ]
        )

        result = list_contact_relationships_for_guardian(
            guardian=self.secondary,
            child=self.child,
        )

        self.assertFalse(result.exists())

    def test_activity_014_inactive_child_history_remains_visible(self):
        self.child.is_active = False
        self.child.save(
            update_fields=["is_active"],
        )

        result = list_contact_relationships_for_guardian(
            guardian=self.primary,
            child=self.child,
        )

        self.assertEqual(
            result.count(),
            2,
        )
