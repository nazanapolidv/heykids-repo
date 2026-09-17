import hashlib
from datetime import timedelta
from unittest.mock import patch
from uuid import uuid4

from django.test import TestCase
from django.utils import timezone
from django.db import connection
from django.test.utils import CaptureQueriesContext

from modules.accounts.models import User
from modules.contacts.exceptions import (
    ContactPairEligibilityError,
    DiscoveryTokenEligibilityError,
    DiscoveryTokenGenerationError,
    DiscoveryTokenInvalidError,
    ContactRequestConflictError,
    ContactRequestEligibilityError,
    ContactDecisionConflictError,
    ContactDecisionEligibilityError,
    ContactDecisionInvalidError,
    ContactRequestNotFoundError,
    ContactCancellationEligibilityError,
    ContactCancellationConflictError,
    ContactRelationshipNotFoundError,
    ContactRevocationConflictError,
    ContactRevocationEligibilityError,
    ContactBlockNotFoundError,
    ContactBlockEligibilityError,
    ContactBlockReasonInvalidError,
    ContactBlockConflictError,
    ContactBlockResolutionNotFoundError,
    ContactBlockResolutionEligibilityError,
    ContactBlockResolutionConflictError,
    ContactDiscoveryNotFoundError,
)
from modules.contacts.models import (
    ContactDiscoveryToken,
    ContactPair,
    DiscoveryTokenStatus,
    ContactApproval,
    ContactBlock,
    ContactBlockReason,
    ContactRelationship,
    ContactRequest,
    ContactRequestStatus,
    DiscoveryMethod,
    ContactBlockStatus,
    ContactRelationshipStatus,
    ContactApprovalDecision,
)
from modules.contacts.services import (
    DISCOVERY_TOKEN_TTL,
    generate_discovery_token,
    get_or_create_contact_pair,
    resolve_discovery_token,
    _child_has_valid_supervision,
    create_contact_request_by_alias,
    create_contact_request_by_token,
    _guardian_can_decide_for_child,
    decide_contact_request,
    cancel_contact_request,
    revoke_contact_relationship,
    block_contact,
    resolve_contact_block,
    can_communicate,
    get_current_communication_relationship,
    discover_contact_by_alias,
    discover_contact_by_token,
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


class GetOrCreateContactPairTests(TestCase):
    def setUp(self):
        self.child_one = User.objects.create_child(
            alias="service.pair.one",
        )
        self.child_two = User.objects.create_child(
            alias="service.pair.two",
        )
        self.adult = User.objects.create_adult(
            email="service-pair-adult@example.com",
            alias="service.pair.adult",
            password="SecurePassword123!",
        )

    def test_pair_001_creates_canonical_pair(self):
        pair = get_or_create_contact_pair(
            child_one=self.child_one,
            child_two=self.child_two,
        )

        expected_a, expected_b = sorted(
            (self.child_one, self.child_two),
            key=lambda user: user.id,
        )

        self.assertEqual(pair.child_a, expected_a)
        self.assertEqual(pair.child_b, expected_b)

    def test_pair_002_reverse_order_returns_same_pair(self):
        first = get_or_create_contact_pair(
            child_one=self.child_one,
            child_two=self.child_two,
        )

        second = get_or_create_contact_pair(
            child_one=self.child_two,
            child_two=self.child_one,
        )

        self.assertEqual(first.pk, second.pk)
        self.assertEqual(
            ContactPair.objects.count(),
            1,
        )

    def test_pair_003_existing_pair_is_reused(self):
        expected_a, expected_b = sorted(
            (self.child_one, self.child_two),
            key=lambda user: user.id,
        )

        existing = ContactPair.objects.create(
            child_a=expected_a,
            child_b=expected_b,
        )

        result = get_or_create_contact_pair(
            child_one=self.child_one,
            child_two=self.child_two,
        )

        self.assertEqual(result.pk, existing.pk)

    def test_pair_004_rejects_same_child(self):
        with self.assertRaises(
            ContactPairEligibilityError
        ):
            get_or_create_contact_pair(
                child_one=self.child_one,
                child_two=self.child_one,
            )

    def test_pair_005_rejects_adult(self):
        with self.assertRaises(
            ContactPairEligibilityError
        ):
            get_or_create_contact_pair(
                child_one=self.child_one,
                child_two=self.adult,
            )

        self.assertFalse(
            ContactPair.objects.exists()
        )

    def test_pair_006_rejects_inactive_child(self):
        self.child_two.is_active = False
        self.child_two.save(
            update_fields=["is_active"],
        )

        with self.assertRaises(
            ContactPairEligibilityError
        ):
            get_or_create_contact_pair(
                child_one=self.child_one,
                child_two=self.child_two,
            )

        self.assertFalse(
            ContactPair.objects.exists()
        )

    def test_pair_007_reloads_current_child_state_from_database(self):
        stale_child = User.objects.get(
            pk=self.child_two.pk,
        )

        self.child_two.is_active = False
        self.child_two.save(
            update_fields=["is_active"],
        )

        self.assertTrue(stale_child.is_active)

        with self.assertRaises(
            ContactPairEligibilityError
        ):
            get_or_create_contact_pair(
                child_one=self.child_one,
                child_two=stale_child,
            )


class GenerateDiscoveryTokenTests(TestCase):
    def setUp(self):
        self.child = User.objects.create_child(
            alias="service.token.child",
        )
        self.adult = User.objects.create_adult(
            email="service-token-adult@example.com",
            alias="service.token.adult",
            password="SecurePassword123!",
        )

    def test_token_001_generates_issued_token_and_raw_value(self):
        token, raw_token = generate_discovery_token(
            child=self.child,
        )

        self.assertTrue(raw_token)
        self.assertEqual(
            token.status,
            DiscoveryTokenStatus.ISSUED,
        )
        self.assertEqual(
            token.child,
            self.child,
        )

    def test_token_002_persists_hash_instead_of_raw_token(self):
        token, raw_token = generate_discovery_token(
            child=self.child,
        )

        expected_hash = hashlib.sha256(
            raw_token.encode("utf-8")
        ).hexdigest()

        self.assertEqual(
            token.token_hash,
            expected_hash,
        )
        self.assertNotEqual(
            token.token_hash,
            raw_token,
        )

        self.assertFalse(
            ContactDiscoveryToken.objects.filter(
                token_hash=raw_token,
            ).exists()
        )

    def test_token_003_uses_ten_minute_ttl(self):
        before = timezone.now()

        token, _ = generate_discovery_token(
            child=self.child,
        )

        after = timezone.now()

        self.assertGreaterEqual(
            token.expires_at,
            before + DISCOVERY_TOKEN_TTL,
        )
        self.assertLessEqual(
            token.expires_at,
            after + DISCOVERY_TOKEN_TTL,
        )

    def test_token_004_new_token_revokes_previous_issued_token(self):
        first, first_raw = generate_discovery_token(
            child=self.child,
        )

        second, second_raw = generate_discovery_token(
            child=self.child,
        )

        first.refresh_from_db()
        second.refresh_from_db()

        self.assertEqual(
            first.status,
            DiscoveryTokenStatus.REVOKED,
        )
        self.assertIsNotNone(first.revoked_at)

        self.assertEqual(
            second.status,
            DiscoveryTokenStatus.ISSUED,
        )

        self.assertNotEqual(
            first_raw,
            second_raw,
        )

        self.assertEqual(
            ContactDiscoveryToken.objects.filter(
                child=self.child,
                status=DiscoveryTokenStatus.ISSUED,
            ).count(),
            1,
        )

    def test_token_005_expired_issued_token_is_revoked_on_regeneration(self):
        old = ContactDiscoveryToken.objects.create(
            child=self.child,
            token_hash="a" * 64,
            status=DiscoveryTokenStatus.ISSUED,
            expires_at=timezone.now() - timedelta(minutes=1),
        )

        new, _ = generate_discovery_token(
            child=self.child,
        )

        old.refresh_from_db()

        self.assertEqual(
            old.status,
            DiscoveryTokenStatus.REVOKED,
        )
        self.assertIsNotNone(old.revoked_at)
        self.assertEqual(
            new.status,
            DiscoveryTokenStatus.ISSUED,
        )

    def test_token_006_rejects_adult(self):
        with self.assertRaises(
            DiscoveryTokenEligibilityError
        ):
            generate_discovery_token(
                child=self.adult,
            )

        self.assertFalse(
            ContactDiscoveryToken.objects.exists()
        )

    def test_token_007_rejects_inactive_child(self):
        self.child.is_active = False
        self.child.save(
            update_fields=["is_active"],
        )

        with self.assertRaises(
            DiscoveryTokenEligibilityError
        ):
            generate_discovery_token(
                child=self.child,
            )

        self.assertFalse(
            ContactDiscoveryToken.objects.exists()
        )

    def test_token_008_reloads_current_child_state_from_database(self):
        stale_child = User.objects.get(
            pk=self.child.pk,
        )

        self.child.is_active = False
        self.child.save(
            update_fields=["is_active"],
        )

        self.assertTrue(stale_child.is_active)

        with self.assertRaises(
            DiscoveryTokenEligibilityError
        ):
            generate_discovery_token(
                child=stale_child,
            )

    @patch(
        "modules.contacts.services.secrets.token_urlsafe",
        side_effect=[
            "collision-token",
            "fresh-token",
        ],
    )
    def test_token_009_retries_after_hash_collision(
        self,
        mocked_token_urlsafe,
    ):
        collision_hash = hashlib.sha256(
            b"collision-token"
        ).hexdigest()

        other_child = User.objects.create_child(
            alias="service.token.other",
        )

        ContactDiscoveryToken.objects.create(
            child=other_child,
            token_hash=collision_hash,
            status=DiscoveryTokenStatus.ISSUED,
            expires_at=timezone.now() + timedelta(minutes=10),
        )

        token, raw_token = generate_discovery_token(
            child=self.child,
        )

        self.assertEqual(
            raw_token,
            "fresh-token",
        )
        self.assertEqual(
            mocked_token_urlsafe.call_count,
            2,
        )
        self.assertEqual(
            token.token_hash,
            hashlib.sha256(
                b"fresh-token"
            ).hexdigest(),
        )

    @patch(
        "modules.contacts.services.secrets.token_urlsafe",
        return_value="always-collision",
    )
    def test_token_010_raises_after_exhausting_generation_attempts(
        self,
        mocked_token_urlsafe,
    ):
        collision_hash = hashlib.sha256(
            b"always-collision"
        ).hexdigest()

        other_child = User.objects.create_child(
            alias="service.token.collision",
        )

        ContactDiscoveryToken.objects.create(
            child=other_child,
            token_hash=collision_hash,
            status=DiscoveryTokenStatus.ISSUED,
            expires_at=timezone.now() + timedelta(minutes=10),
        )

        with self.assertRaises(
            DiscoveryTokenGenerationError
        ):
            generate_discovery_token(
                child=self.child,
            )

        self.assertEqual(
            mocked_token_urlsafe.call_count,
            3,
        )

        self.assertFalse(
            ContactDiscoveryToken.objects.filter(
                child=self.child,
                status=DiscoveryTokenStatus.ISSUED,
            ).exists()
        )
    def test_token_011_resolves_valid_raw_token_without_consuming_it(self):
        token, raw_token = generate_discovery_token(
            child=self.child,
        )

        resolved_child = resolve_discovery_token(
            raw_token=raw_token,
        )

        token.refresh_from_db()

        self.assertEqual(
            resolved_child.pk,
            self.child.pk,
        )
        self.assertEqual(
            token.status,
            DiscoveryTokenStatus.ISSUED,
        )
        self.assertIsNone(token.used_by)
        self.assertIsNone(token.used_at)

    def test_token_012_rejects_unknown_token(self):
        with self.assertRaises(
            DiscoveryTokenInvalidError
        ):
            resolve_discovery_token(
                raw_token="unknown-token",
            )

    def test_token_013_rejects_expired_token(self):
        raw_token = "expired-token"

        ContactDiscoveryToken.objects.create(
            child=self.child,
            token_hash=hashlib.sha256(
                raw_token.encode("utf-8")
            ).hexdigest(),
            status=DiscoveryTokenStatus.ISSUED,
            expires_at=timezone.now() - timedelta(seconds=1),
        )

        with self.assertRaises(
            DiscoveryTokenInvalidError
        ):
            resolve_discovery_token(
                raw_token=raw_token,
            )

    def test_token_014_rejects_revoked_token(self):
        token, raw_token = generate_discovery_token(
            child=self.child,
        )

        token.status = DiscoveryTokenStatus.REVOKED
        token.revoked_at = timezone.now()
        token.save(
            update_fields=[
                "status",
                "revoked_at",
            ]
        )

        with self.assertRaises(
            DiscoveryTokenInvalidError
        ):
            resolve_discovery_token(
                raw_token=raw_token,
            )

    def test_token_015_rejects_used_token(self):
        token, raw_token = generate_discovery_token(
            child=self.child,
        )

        other_child = User.objects.create_child(
            alias="service.token.consumer",
        )

        token.status = DiscoveryTokenStatus.USED
        token.used_by = other_child
        token.used_at = timezone.now()
        token.save(
            update_fields=[
                "status",
                "used_by",
                "used_at",
            ]
        )

        with self.assertRaises(
            DiscoveryTokenInvalidError
        ):
            resolve_discovery_token(
                raw_token=raw_token,
            )

    def test_token_016_rejects_token_when_owner_becomes_inactive(self):
        _, raw_token = generate_discovery_token(
            child=self.child,
        )

        self.child.is_active = False
        self.child.save(
            update_fields=["is_active"],
        )

        with self.assertRaises(
            DiscoveryTokenInvalidError
        ):
            resolve_discovery_token(
                raw_token=raw_token,
            )

    def test_token_017_rejects_empty_token(self):
        for raw_token in ("", "   "):
            with self.subTest(raw_token=raw_token):
                with self.assertRaises(
                    DiscoveryTokenInvalidError
                ):
                    resolve_discovery_token(
                        raw_token=raw_token,
                    )


class ChildValidSupervisionTests(TestCase):
    def setUp(self):
        self.primary = User.objects.create_adult(
            email="supervision-primary@example.com",
            alias="supervision.primary",
            password="SecurePassword123!",
        )
        self.secondary = User.objects.create_adult(
            email="supervision-secondary@example.com",
            alias="supervision.secondary",
            password="SecurePassword123!",
        )
        self.child = User.objects.create_child(
            alias="supervision.child",
        )

        self.family = Family.objects.create(
            name="Supervision Family",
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

    def test_supervision_001_valid_primary_structure_returns_true(self):
        self.assertTrue(
            _child_has_valid_supervision(
                child=self.child,
            )
        )

    def test_supervision_002_inactive_child_returns_false(self):
        self.child.is_active = False
        self.child.save(
            update_fields=["is_active"],
        )

        self.assertFalse(
            _child_has_valid_supervision(
                child=self.child,
            )
        )

    def test_supervision_003_archived_family_returns_false(self):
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

        self.assertFalse(
            _child_has_valid_supervision(
                child=self.child,
            )
        )

    def test_supervision_004_removed_child_membership_returns_false(self):
        self.child_membership.status = MembershipStatus.REMOVED
        self.child_membership.save(
            update_fields=[
                "status",
                "updated_at",
            ]
        )

        self.assertFalse(
            _child_has_valid_supervision(
                child=self.child,
            )
        )

    def test_supervision_005_removed_primary_membership_returns_false(self):
        self.primary_membership.status = MembershipStatus.REMOVED
        self.primary_membership.save(
            update_fields=[
                "status",
                "updated_at",
            ]
        )

        self.assertFalse(
            _child_has_valid_supervision(
                child=self.child,
            )
        )

    def test_supervision_006_inactive_primary_returns_false(self):
        self.primary.is_active = False
        self.primary.save(
            update_fields=["is_active"],
        )

        self.assertFalse(
            _child_has_valid_supervision(
                child=self.child,
            )
        )

    def test_supervision_007_revoked_primary_returns_false(self):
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

        self.assertFalse(
            _child_has_valid_supervision(
                child=self.child,
            )
        )

    def test_supervision_008_secondary_does_not_replace_primary(self):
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

        self.assertTrue(
            GuardianRelationship.objects.filter(
                pk=self.secondary_relationship.pk,
                status=GuardianRelationshipStatus.ACTIVE,
            ).exists()
        )

        self.assertFalse(
            _child_has_valid_supervision(
                child=self.child,
            )
        )

    def test_supervision_009_adult_is_never_valid_supervised_child(self):
        self.assertFalse(
            _child_has_valid_supervision(
                child=self.primary,
            )
        )


class CreateContactRequestByAliasTests(TestCase):
    def setUp(self):
        self.primary_a = User.objects.create_adult(
            email="request-primary-a@example.com",
            alias="request.primary.a",
            password="SecurePassword123!",
        )
        self.primary_b = User.objects.create_adult(
            email="request-primary-b@example.com",
            alias="request.primary.b",
            password="SecurePassword123!",
        )

        self.child_a = User.objects.create_child(
            alias="request.service.a",
        )
        self.child_b = User.objects.create_child(
            alias="request.service.b",
        )

        self.family_a = Family.objects.create(
            name="Request Family A",
            created_by=self.primary_a,
        )
        self.family_b = Family.objects.create(
            name="Request Family B",
            created_by=self.primary_b,
        )

        FamilyMembership.objects.create(
            family=self.family_a,
            user=self.primary_a,
        )
        FamilyMembership.objects.create(
            family=self.family_a,
            user=self.child_a,
        )
        FamilyMembership.objects.create(
            family=self.family_b,
            user=self.primary_b,
        )
        FamilyMembership.objects.create(
            family=self.family_b,
            user=self.child_b,
        )

        GuardianRelationship.objects.create(
            family=self.family_a,
            guardian=self.primary_a,
            child=self.child_a,
            role=GuardianRole.PRIMARY,
            created_by=self.primary_a,
        )
        GuardianRelationship.objects.create(
            family=self.family_b,
            guardian=self.primary_b,
            child=self.child_b,
            role=GuardianRole.PRIMARY,
            created_by=self.primary_b,
        )

    def test_request_alias_001_creates_pending_request(self):
        contact_request = create_contact_request_by_alias(
            requester=self.child_a,
            alias=self.child_b.alias,
        )

        self.assertEqual(
            contact_request.status,
            ContactRequestStatus.PENDING,
        )
        self.assertEqual(
            contact_request.discovery_method,
            DiscoveryMethod.ALIAS,
        )
        self.assertIsNone(
            contact_request.discovery_token,
        )

    def test_request_alias_002_creates_two_pending_approvals(self):
        contact_request = create_contact_request_by_alias(
            requester=self.child_a,
            alias=self.child_b.alias,
        )

        approvals = ContactApproval.objects.filter(
            contact_request=contact_request,
        )

        self.assertEqual(
            approvals.count(),
            2,
        )
        self.assertSetEqual(
            set(
                approvals.values_list(
                    "child_id",
                    flat=True,
                )
            ),
            {
                self.child_a.pk,
                self.child_b.pk,
            },
        )

    def test_request_alias_003_normalizes_exact_alias(self):
        contact_request = create_contact_request_by_alias(
            requester=self.child_a,
            alias="  REQUEST.SERVICE.B  ",
        )

        self.assertEqual(
            contact_request.target_id,
            self.child_b.pk,
        )

    def test_request_alias_004_rejects_unknown_alias(self):
        with self.assertRaises(
            ContactRequestEligibilityError
        ):
            create_contact_request_by_alias(
                requester=self.child_a,
                alias="does.not.exist",
            )

        self.assertFalse(
            ContactRequest.objects.exists()
        )

    def test_request_alias_005_rejects_self_request(self):
        with self.assertRaises(
            ContactRequestEligibilityError
        ):
            create_contact_request_by_alias(
                requester=self.child_a,
                alias=self.child_a.alias,
            )

        self.assertFalse(
            ContactRequest.objects.exists()
        )

    def test_request_alias_006_requires_requester_supervision(self):
        self.family_a.status = FamilyStatus.ARCHIVED
        self.family_a.archived_by = self.primary_a
        self.family_a.archived_at = timezone.now()
        self.family_a.save(
            update_fields=[
                "status",
                "archived_by",
                "archived_at",
                "updated_at",
            ]
        )

        with self.assertRaises(
            ContactRequestEligibilityError
        ):
            create_contact_request_by_alias(
                requester=self.child_a,
                alias=self.child_b.alias,
            )

        self.assertFalse(
            ContactRequest.objects.exists()
        )

    def test_request_alias_007_requires_target_supervision(self):
        self.family_b.status = FamilyStatus.ARCHIVED
        self.family_b.archived_by = self.primary_b
        self.family_b.archived_at = timezone.now()
        self.family_b.save(
            update_fields=[
                "status",
                "archived_by",
                "archived_at",
                "updated_at",
            ]
        )

        with self.assertRaises(
            ContactRequestEligibilityError
        ):
            create_contact_request_by_alias(
                requester=self.child_a,
                alias=self.child_b.alias,
            )

        self.assertFalse(
            ContactRequest.objects.exists()
        )

    def test_request_alias_008_rejects_second_pending_request_same_pair(self):
        create_contact_request_by_alias(
            requester=self.child_a,
            alias=self.child_b.alias,
        )

        with self.assertRaises(
            ContactRequestConflictError
        ):
            create_contact_request_by_alias(
                requester=self.child_b,
                alias=self.child_a.alias,
            )

        self.assertEqual(
            ContactRequest.objects.count(),
            1,
        )

    def test_request_alias_009_creates_no_relationship_before_approval(self):
        create_contact_request_by_alias(
            requester=self.child_a,
            alias=self.child_b.alias,
        )

        self.assertFalse(
            ContactRelationship.objects.exists()
        )

    def _create_approved_relationship_for_children(self):
        pair = get_or_create_contact_pair(
            child_one=self.child_a,
            child_two=self.child_b,
        )

        historical_request = ContactRequest.objects.create(
            pair=pair,
            requester=self.child_a,
            target=self.child_b,
            discovery_method=DiscoveryMethod.ALIAS,
            status=ContactRequestStatus.APPROVED,
            resolved_by=self.primary_a,
            resolved_at=timezone.now(),
        )

        relationship = ContactRelationship.objects.create(
            pair=pair,
            source_request=historical_request,
        )

        return pair, historical_request, relationship

    def test_request_alias_010_rejects_active_relationship(self):
        self._create_approved_relationship_for_children()

        with self.assertRaises(
            ContactRequestConflictError
        ):
            create_contact_request_by_alias(
                requester=self.child_a,
                alias=self.child_b.alias,
            )

        self.assertFalse(
            ContactRequest.objects.filter(
                status=ContactRequestStatus.PENDING,
            ).exists()
        )

    def test_request_alias_011_active_block_prevents_recontact(self):
        pair, _, relationship = (
            self._create_approved_relationship_for_children()
        )

        relationship.status = (
            ContactRelationshipStatus.REVOKED
        )
        relationship.revoked_by = self.primary_a
        relationship.revoked_at = timezone.now()
        relationship.save(
            update_fields=[
                "status",
                "revoked_by",
                "revoked_at",
                "updated_at",
            ]
        )

        block = ContactBlock.objects.create(
            pair=pair,
            origin_relationship=relationship,
            blocker=self.child_a,
            blocked=self.child_b,
            reason=ContactBlockReason.NO_LONGER_WANT_CONTACT,
        )

        with self.assertRaises(
            ContactRequestConflictError
        ):
            create_contact_request_by_alias(
                requester=self.child_b,
                alias=self.child_a.alias,
            )

        self.assertEqual(
            block.status,
            ContactBlockStatus.ACTIVE,
        )
        self.assertFalse(
            ContactRequest.objects.filter(
                status=ContactRequestStatus.PENDING,
            ).exists()
        )

    def test_request_alias_012_resolved_block_allows_recontact(self):
        pair, _, relationship = (
            self._create_approved_relationship_for_children()
        )

        relationship.status = (
            ContactRelationshipStatus.REVOKED
        )
        relationship.revoked_by = self.primary_a
        relationship.revoked_at = timezone.now()
        relationship.save(
            update_fields=[
                "status",
                "revoked_by",
                "revoked_at",
                "updated_at",
            ]
        )

        block = ContactBlock.objects.create(
            pair=pair,
            origin_relationship=relationship,
            blocker=self.child_a,
            blocked=self.child_b,
            reason=ContactBlockReason.NO_LONGER_WANT_CONTACT,
        )

        block.status = ContactBlockStatus.RESOLVED
        block.resolved_by = self.primary_a
        block.resolved_at = timezone.now()
        block.save(
            update_fields=[
                "status",
                "resolved_by",
                "resolved_at",
                "updated_at",
            ]
        )

        contact_request = create_contact_request_by_alias(
            requester=self.child_b,
            alias=self.child_a.alias,
        )

        self.assertEqual(
            contact_request.status,
            ContactRequestStatus.PENDING,
        )

class CreateContactRequestByTokenTests(TestCase):
    def setUp(self):
        self.primary_a = User.objects.create_adult(
            email="qr-primary-a@example.com",
            alias="qr.primary.a",
            password="SecurePassword123!",
        )
        self.primary_b = User.objects.create_adult(
            email="qr-primary-b@example.com",
            alias="qr.primary.b",
            password="SecurePassword123!",
        )

        self.child_a = User.objects.create_child(
            alias="qr.requester.a",
        )
        self.child_b = User.objects.create_child(
            alias="qr.target.b",
        )

        self.family_a = Family.objects.create(
            name="QR Family A",
            created_by=self.primary_a,
        )
        self.family_b = Family.objects.create(
            name="QR Family B",
            created_by=self.primary_b,
        )

        FamilyMembership.objects.create(
            family=self.family_a,
            user=self.primary_a,
        )
        FamilyMembership.objects.create(
            family=self.family_a,
            user=self.child_a,
        )
        FamilyMembership.objects.create(
            family=self.family_b,
            user=self.primary_b,
        )
        FamilyMembership.objects.create(
            family=self.family_b,
            user=self.child_b,
        )

        GuardianRelationship.objects.create(
            family=self.family_a,
            guardian=self.primary_a,
            child=self.child_a,
            role=GuardianRole.PRIMARY,
            created_by=self.primary_a,
        )
        GuardianRelationship.objects.create(
            family=self.family_b,
            guardian=self.primary_b,
            child=self.child_b,
            role=GuardianRole.PRIMARY,
            created_by=self.primary_b,
        )

    def test_request_qr_001_creates_request_and_consumes_token(self):
        token, raw_token = generate_discovery_token(
            child=self.child_b,
        )

        contact_request = create_contact_request_by_token(
            requester=self.child_a,
            raw_token=raw_token,
        )

        token.refresh_from_db()

        self.assertEqual(
            contact_request.status,
            ContactRequestStatus.PENDING,
        )
        self.assertEqual(
            contact_request.discovery_method,
            DiscoveryMethod.QR,
        )
        self.assertEqual(
            contact_request.discovery_token_id,
            token.pk,
        )

        self.assertEqual(
            token.status,
            DiscoveryTokenStatus.USED,
        )
        self.assertEqual(
            token.used_by_id,
            self.child_a.pk,
        )
        self.assertIsNotNone(token.used_at)

    def test_request_qr_002_creates_two_pending_approvals(self):
        _, raw_token = generate_discovery_token(
            child=self.child_b,
        )

        contact_request = create_contact_request_by_token(
            requester=self.child_a,
            raw_token=raw_token,
        )

        approvals = ContactApproval.objects.filter(
            contact_request=contact_request,
        )

        self.assertEqual(approvals.count(), 2)
        self.assertSetEqual(
            set(
                approvals.values_list(
                    "child_id",
                    flat=True,
                )
            ),
            {
                self.child_a.pk,
                self.child_b.pk,
            },
        )

    def test_request_qr_003_used_token_cannot_be_reused(self):
        _, raw_token = generate_discovery_token(
            child=self.child_b,
        )

        create_contact_request_by_token(
            requester=self.child_a,
            raw_token=raw_token,
        )

        with self.assertRaises(
            DiscoveryTokenInvalidError
        ):
            create_contact_request_by_token(
                requester=self.child_a,
                raw_token=raw_token,
            )

        self.assertEqual(
            ContactRequest.objects.count(),
            1,
        )

    def test_request_qr_004_rejects_unknown_token(self):
        with self.assertRaises(
            DiscoveryTokenInvalidError
        ):
            create_contact_request_by_token(
                requester=self.child_a,
                raw_token="unknown-token",
            )

        self.assertFalse(
            ContactRequest.objects.exists()
        )

    def test_request_qr_005_rejects_self_token(self):
        _, raw_token = generate_discovery_token(
            child=self.child_a,
        )

        with self.assertRaises(
            ContactRequestEligibilityError
        ):
            create_contact_request_by_token(
                requester=self.child_a,
                raw_token=raw_token,
            )

        self.assertFalse(
            ContactRequest.objects.exists()
        )

    def test_request_qr_006_requester_without_supervision_keeps_token_issued(
        self,
    ):
        token, raw_token = generate_discovery_token(
            child=self.child_b,
        )

        self.family_a.status = FamilyStatus.ARCHIVED
        self.family_a.archived_by = self.primary_a
        self.family_a.archived_at = timezone.now()
        self.family_a.save(
            update_fields=[
                "status",
                "archived_by",
                "archived_at",
                "updated_at",
            ]
        )

        with self.assertRaises(
            ContactRequestEligibilityError
        ):
            create_contact_request_by_token(
                requester=self.child_a,
                raw_token=raw_token,
            )

        token.refresh_from_db()

        self.assertEqual(
            token.status,
            DiscoveryTokenStatus.ISSUED,
        )
        self.assertIsNone(token.used_by)
        self.assertIsNone(token.used_at)

    def test_request_qr_007_target_without_supervision_keeps_token_issued(
        self,
    ):
        token, raw_token = generate_discovery_token(
            child=self.child_b,
        )

        self.family_b.status = FamilyStatus.ARCHIVED
        self.family_b.archived_by = self.primary_b
        self.family_b.archived_at = timezone.now()
        self.family_b.save(
            update_fields=[
                "status",
                "archived_by",
                "archived_at",
                "updated_at",
            ]
        )

        with self.assertRaises(
            ContactRequestEligibilityError
        ):
            create_contact_request_by_token(
                requester=self.child_a,
                raw_token=raw_token,
            )

        token.refresh_from_db()

        self.assertEqual(
            token.status,
            DiscoveryTokenStatus.ISSUED,
        )

    def test_request_qr_008_pending_conflict_does_not_consume_token(self):
        create_contact_request_by_alias(
            requester=self.child_a,
            alias=self.child_b.alias,
        )

        token, raw_token = generate_discovery_token(
            child=self.child_b,
        )

        with self.assertRaises(
            ContactRequestConflictError
        ):
            create_contact_request_by_token(
                requester=self.child_a,
                raw_token=raw_token,
            )

        token.refresh_from_db()

        self.assertEqual(
            token.status,
            DiscoveryTokenStatus.ISSUED,
        )
        self.assertIsNone(token.used_by)
        self.assertIsNone(token.used_at)

    def test_request_qr_009_expired_token_is_invalid(self):
        token, raw_token = generate_discovery_token(
            child=self.child_b,
        )

        token.expires_at = (
            timezone.now() - timedelta(seconds=1)
        )
        token.save(
            update_fields=["expires_at"],
        )

        with self.assertRaises(
            DiscoveryTokenInvalidError
        ):
            create_contact_request_by_token(
                requester=self.child_a,
                raw_token=raw_token,
            )

        self.assertFalse(
            ContactRequest.objects.exists()
        )

    def test_request_qr_010_revoked_token_is_invalid(self):
        token, raw_token = generate_discovery_token(
            child=self.child_b,
        )

        token.status = DiscoveryTokenStatus.REVOKED
        token.revoked_at = timezone.now()
        token.save(
            update_fields=[
                "status",
                "revoked_at",
            ]
        )

        with self.assertRaises(
            DiscoveryTokenInvalidError
        ):
            create_contact_request_by_token(
                requester=self.child_a,
                raw_token=raw_token,
            )

        self.assertFalse(
            ContactRequest.objects.exists()
        )

class GuardianCanDecideForChildTests(TestCase):
    def setUp(self):
        self.primary = User.objects.create_adult(
            email="decision-primary@example.com",
            alias="decision.primary",
            password="SecurePassword123!",
        )
        self.secondary = User.objects.create_adult(
            email="decision-secondary@example.com",
            alias="decision.secondary",
            password="SecurePassword123!",
        )
        self.child = User.objects.create_child(
            alias="decision.child",
        )

        self.family = Family.objects.create(
            name="Decision Family",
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

        GuardianRelationship.objects.create(
            family=self.family,
            guardian=self.secondary,
            child=self.child,
            role=GuardianRole.SECONDARY,
            created_by=self.primary,
        )

    def test_decision_actor_001_primary_is_authorized(self):
        self.assertTrue(
            _guardian_can_decide_for_child(
                guardian=self.primary,
                child=self.child,
            )
        )

    def test_decision_actor_002_secondary_is_not_authorized(self):
        self.assertFalse(
            _guardian_can_decide_for_child(
                guardian=self.secondary,
                child=self.child,
            )
        )

    def test_decision_actor_003_inactive_guardian_is_not_authorized(self):
        self.primary.is_active = False
        self.primary.save(update_fields=["is_active"])

        self.assertFalse(
            _guardian_can_decide_for_child(
                guardian=self.primary,
                child=self.child,
            )
        )

    def test_decision_actor_004_inactive_child_is_not_authorized(self):
        self.child.is_active = False
        self.child.save(update_fields=["is_active"])

        self.assertFalse(
            _guardian_can_decide_for_child(
                guardian=self.primary,
                child=self.child,
            )
        )

    def test_decision_actor_005_archived_family_is_not_authorized(self):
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

        self.assertFalse(
            _guardian_can_decide_for_child(
                guardian=self.primary,
                child=self.child,
            )
        )

    def test_decision_actor_006_removed_guardian_membership_is_not_authorized(
        self,
    ):
        self.primary_membership.status = MembershipStatus.REMOVED
        self.primary_membership.save(
            update_fields=[
                "status",
                "updated_at",
            ]
        )

        self.assertFalse(
            _guardian_can_decide_for_child(
                guardian=self.primary,
                child=self.child,
            )
        )

    def test_decision_actor_007_removed_child_membership_is_not_authorized(
        self,
    ):
        self.child_membership.status = MembershipStatus.REMOVED
        self.child_membership.save(
            update_fields=[
                "status",
                "updated_at",
            ]
        )

        self.assertFalse(
            _guardian_can_decide_for_child(
                guardian=self.primary,
                child=self.child,
            )
        )

    def test_decision_actor_008_revoked_primary_is_not_authorized(self):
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

        self.assertFalse(
            _guardian_can_decide_for_child(
                guardian=self.primary,
                child=self.child,
            )
        )

class DecideContactRequestTests(TestCase):
    def setUp(self):
        self.primary_a = User.objects.create_adult(
            email="decide-a@example.com",
            alias="decide.primary.a",
            password="SecurePassword123!",
        )
        self.primary_b = User.objects.create_adult(
            email="decide-b@example.com",
            alias="decide.primary.b",
            password="SecurePassword123!",
        )
        self.secondary_a = User.objects.create_adult(
            email="decide-secondary@example.com",
            alias="decide.secondary",
            password="SecurePassword123!",
        )

        self.child_a = User.objects.create_child(
            alias="decide.child.a",
        )
        self.child_b = User.objects.create_child(
            alias="decide.child.b",
        )

        self.family_a = Family.objects.create(
            name="Decision Family A",
            created_by=self.primary_a,
        )
        self.family_b = Family.objects.create(
            name="Decision Family B",
            created_by=self.primary_b,
        )

        for user in (
            self.primary_a,
            self.secondary_a,
            self.child_a,
        ):
            FamilyMembership.objects.create(
                family=self.family_a,
                user=user,
            )

        for user in (
            self.primary_b,
            self.child_b,
        ):
            FamilyMembership.objects.create(
                family=self.family_b,
                user=user,
            )

        GuardianRelationship.objects.create(
            family=self.family_a,
            guardian=self.primary_a,
            child=self.child_a,
            role=GuardianRole.PRIMARY,
            created_by=self.primary_a,
        )

        GuardianRelationship.objects.create(
            family=self.family_a,
            guardian=self.secondary_a,
            child=self.child_a,
            role=GuardianRole.SECONDARY,
            created_by=self.primary_a,
        )

        GuardianRelationship.objects.create(
            family=self.family_b,
            guardian=self.primary_b,
            child=self.child_b,
            role=GuardianRole.PRIMARY,
            created_by=self.primary_b,
        )

        self.contact_request = (
            create_contact_request_by_alias(
                requester=self.child_a,
                alias=self.child_b.alias,
            )
        )

        self.approval_a = ContactApproval.objects.get(
            contact_request=self.contact_request,
            child=self.child_a,
        )
        self.approval_b = ContactApproval.objects.get(
            contact_request=self.contact_request,
            child=self.child_b,
        )

    def test_decide_001_first_approval_keeps_request_pending(self):
        decide_contact_request(
            guardian=self.primary_a,
            approval_id=self.approval_a.pk,
            decision=ContactApprovalDecision.APPROVED,
        )

        self.contact_request.refresh_from_db()
        self.approval_a.refresh_from_db()

        self.assertEqual(
            self.approval_a.decision,
            ContactApprovalDecision.APPROVED,
        )
        self.assertEqual(
            self.approval_a.decided_by_id,
            self.primary_a.pk,
        )
        self.assertIsNotNone(
            self.approval_a.decided_at,
        )

        self.assertEqual(
            self.contact_request.status,
            ContactRequestStatus.PENDING,
        )

        self.assertFalse(
            ContactRelationship.objects.exists()
        )

    def test_decide_002_second_approval_creates_relationship(self):
        decide_contact_request(
            guardian=self.primary_a,
            approval_id=self.approval_a.pk,
            decision=ContactApprovalDecision.APPROVED,
        )

        decide_contact_request(
            guardian=self.primary_b,
            approval_id=self.approval_b.pk,
            decision=ContactApprovalDecision.APPROVED,
        )

        self.contact_request.refresh_from_db()

        self.assertEqual(
            self.contact_request.status,
            ContactRequestStatus.APPROVED,
        )
        self.assertEqual(
            self.contact_request.resolved_by_id,
            self.primary_b.pk,
        )
        self.assertIsNotNone(
            self.contact_request.resolved_at,
        )

        relationship = ContactRelationship.objects.get(
            source_request=self.contact_request,
        )

        self.assertEqual(
            relationship.pair_id,
            self.contact_request.pair_id,
        )
        self.assertEqual(
            relationship.status,
            ContactRelationshipStatus.ACTIVE,
        )

    def test_decide_003_rejection_terminates_request_without_relationship(
        self,
    ):
        decide_contact_request(
            guardian=self.primary_b,
            approval_id=self.approval_b.pk,
            decision=ContactApprovalDecision.REJECTED,
        )

        self.contact_request.refresh_from_db()
        self.approval_b.refresh_from_db()

        self.assertEqual(
            self.approval_b.decision,
            ContactApprovalDecision.REJECTED,
        )
        self.assertEqual(
            self.contact_request.status,
            ContactRequestStatus.REJECTED,
        )
        self.assertEqual(
            self.contact_request.resolved_by_id,
            self.primary_b.pk,
        )

        self.assertFalse(
            ContactRelationship.objects.exists()
        )

    def test_decide_004_secondary_cannot_decide(self):
        with self.assertRaises(
            ContactDecisionEligibilityError
        ):
            decide_contact_request(
                guardian=self.secondary_a,
                approval_id=self.approval_a.pk,
                decision=ContactApprovalDecision.APPROVED,
            )

        self.approval_a.refresh_from_db()

        self.assertEqual(
            self.approval_a.decision,
            ContactApprovalDecision.PENDING,
        )

    def test_decide_005_primary_cannot_decide_other_child_approval(self):
        with self.assertRaises(
            ContactDecisionEligibilityError
        ):
            decide_contact_request(
                guardian=self.primary_a,
                approval_id=self.approval_b.pk,
                decision=ContactApprovalDecision.APPROVED,
            )

        self.approval_b.refresh_from_db()

        self.assertEqual(
            self.approval_b.decision,
            ContactApprovalDecision.PENDING,
        )

    def test_decide_006_same_approval_cannot_be_decided_twice(self):
        decide_contact_request(
            guardian=self.primary_a,
            approval_id=self.approval_a.pk,
            decision=ContactApprovalDecision.APPROVED,
        )

        with self.assertRaises(
            ContactDecisionConflictError
        ):
            decide_contact_request(
                guardian=self.primary_a,
                approval_id=self.approval_a.pk,
                decision=ContactApprovalDecision.REJECTED,
            )

        self.approval_a.refresh_from_db()

        self.assertEqual(
            self.approval_a.decision,
            ContactApprovalDecision.APPROVED,
        )

    def test_decide_007_terminal_request_is_immutable(self):
        decide_contact_request(
            guardian=self.primary_b,
            approval_id=self.approval_b.pk,
            decision=ContactApprovalDecision.REJECTED,
        )

        with self.assertRaises(
            ContactDecisionConflictError
        ):
            decide_contact_request(
                guardian=self.primary_a,
                approval_id=self.approval_a.pk,
                decision=ContactApprovalDecision.APPROVED,
            )

        self.approval_a.refresh_from_db()

        self.assertEqual(
            self.approval_a.decision,
            ContactApprovalDecision.PENDING,
        )

        self.assertFalse(
            ContactRelationship.objects.exists()
        )

    def test_decide_008_pending_is_not_a_valid_decision(self):
        with self.assertRaises(
            ContactDecisionInvalidError
        ):
            decide_contact_request(
                guardian=self.primary_a,
                approval_id=self.approval_a.pk,
                decision=ContactApprovalDecision.PENDING,
            )

        self.approval_a.refresh_from_db()

        self.assertEqual(
            self.approval_a.decision,
            ContactApprovalDecision.PENDING,
        )

    def test_decide_009_other_child_becoming_inactive_blocks_transition(
        self,
    ):
        self.child_b.is_active = False
        self.child_b.save(
            update_fields=["is_active"],
        )

        with self.assertRaises(
            ContactDecisionEligibilityError
        ):
            decide_contact_request(
                guardian=self.primary_a,
                approval_id=self.approval_a.pk,
                decision=ContactApprovalDecision.APPROVED,
            )

        self.approval_a.refresh_from_db()

        self.assertEqual(
            self.approval_a.decision,
            ContactApprovalDecision.PENDING,
        )

class CancelContactRequestTests(TestCase):
    def setUp(self):
        self.primary_a = User.objects.create_adult(
            email="cancel-primary-a@example.com",
            alias="cancel.primary.a",
            password="SecurePassword123!",
        )
        self.primary_b = User.objects.create_adult(
            email="cancel-primary-b@example.com",
            alias="cancel.primary.b",
            password="SecurePassword123!",
        )

        self.child_a = User.objects.create_child(
            alias="cancel.child.a",
        )
        self.child_b = User.objects.create_child(
            alias="cancel.child.b",
        )

        self.family_a = Family.objects.create(
            name="Cancel Family A",
            created_by=self.primary_a,
        )
        self.family_b = Family.objects.create(
            name="Cancel Family B",
            created_by=self.primary_b,
        )

        for family, guardian, child in (
            (self.family_a, self.primary_a, self.child_a),
            (self.family_b, self.primary_b, self.child_b),
        ):
            FamilyMembership.objects.create(
                family=family,
                user=guardian,
            )
            FamilyMembership.objects.create(
                family=family,
                user=child,
            )
            GuardianRelationship.objects.create(
                family=family,
                guardian=guardian,
                child=child,
                role=GuardianRole.PRIMARY,
                created_by=guardian,
            )

        self.contact_request = create_contact_request_by_alias(
            requester=self.child_a,
            alias=self.child_b.alias,
        )

        self.approval_a = ContactApproval.objects.get(
            contact_request=self.contact_request,
            child=self.child_a,
        )
        self.approval_b = ContactApproval.objects.get(
            contact_request=self.contact_request,
            child=self.child_b,
        )

    def test_cancel_001_requester_cancels_pending_request(self):
        result = cancel_contact_request(
            requester=self.child_a,
            request_id=self.contact_request.pk,
        )

        self.contact_request.refresh_from_db()

        self.assertEqual(
            result.pk,
            self.contact_request.pk,
        )
        self.assertEqual(
            self.contact_request.status,
            ContactRequestStatus.CANCELLED,
        )
        self.assertEqual(
            self.contact_request.resolved_by_id,
            self.child_a.pk,
        )
        self.assertIsNotNone(
            self.contact_request.resolved_at,
        )

    def test_cancel_002_preserves_approvals_and_creates_no_relationship(
        self,
    ):
        cancel_contact_request(
            requester=self.child_a,
            request_id=self.contact_request.pk,
        )

        approvals = ContactApproval.objects.filter(
            contact_request=self.contact_request,
        )

        self.assertEqual(approvals.count(), 2)
        self.assertEqual(
            approvals.filter(
                decision=ContactApprovalDecision.PENDING,
            ).count(),
            2,
        )
        self.assertFalse(
            ContactRelationship.objects.exists()
        )

    def test_cancel_003_target_cannot_cancel(self):
        with self.assertRaises(
            ContactRequestNotFoundError
        ):
            cancel_contact_request(
                requester=self.child_b,
                request_id=self.contact_request.pk,
            )

        self.contact_request.refresh_from_db()
        self.assertEqual(
            self.contact_request.status,
            ContactRequestStatus.PENDING,
        )

    def test_cancel_004_adult_cannot_cancel(self):
        with self.assertRaises(
            ContactCancellationEligibilityError
        ):
            cancel_contact_request(
                requester=self.primary_a,
                request_id=self.contact_request.pk,
            )

    def test_cancel_005_missing_or_invalid_id_is_not_found(self):
        for request_id in (
            uuid4(),
            "not-a-uuid",
        ):
            with self.subTest(request_id=request_id):
                with self.assertRaises(
                    ContactRequestNotFoundError
                ):
                    cancel_contact_request(
                        requester=self.child_a,
                        request_id=request_id,
                    )

    def test_cancel_006_can_cancel_after_one_parental_approval(self):
        decide_contact_request(
            guardian=self.primary_a,
            approval_id=self.approval_a.pk,
            decision=ContactApprovalDecision.APPROVED,
        )

        cancel_contact_request(
            requester=self.child_a,
            request_id=self.contact_request.pk,
        )

        self.contact_request.refresh_from_db()
        self.approval_a.refresh_from_db()
        self.approval_b.refresh_from_db()

        self.assertEqual(
            self.contact_request.status,
            ContactRequestStatus.CANCELLED,
        )
        self.assertEqual(
            self.approval_a.decision,
            ContactApprovalDecision.APPROVED,
        )
        self.assertEqual(
            self.approval_b.decision,
            ContactApprovalDecision.PENDING,
        )
        self.assertFalse(
            ContactRelationship.objects.exists()
        )

    def test_cancel_007_cancelled_request_is_immutable(self):
        cancel_contact_request(
            requester=self.child_a,
            request_id=self.contact_request.pk,
        )

        with self.assertRaises(
            ContactCancellationConflictError
        ):
            cancel_contact_request(
                requester=self.child_a,
                request_id=self.contact_request.pk,
            )

        self.contact_request.refresh_from_db()
        self.assertEqual(
            self.contact_request.status,
            ContactRequestStatus.CANCELLED,
        )

    def test_cancel_008_cannot_cancel_approved_request(self):
        decide_contact_request(
            guardian=self.primary_a,
            approval_id=self.approval_a.pk,
            decision=ContactApprovalDecision.APPROVED,
        )
        decide_contact_request(
            guardian=self.primary_b,
            approval_id=self.approval_b.pk,
            decision=ContactApprovalDecision.APPROVED,
        )

        with self.assertRaises(
            ContactCancellationConflictError
        ):
            cancel_contact_request(
                requester=self.child_a,
                request_id=self.contact_request.pk,
            )

        self.contact_request.refresh_from_db()
        self.assertEqual(
            self.contact_request.status,
            ContactRequestStatus.APPROVED,
        )
        self.assertEqual(
            ContactRelationship.objects.count(),
            1,
        )

    def test_cancel_009_cannot_cancel_rejected_request(self):
        decide_contact_request(
            guardian=self.primary_b,
            approval_id=self.approval_b.pk,
            decision=ContactApprovalDecision.REJECTED,
        )

        with self.assertRaises(
            ContactCancellationConflictError
        ):
            cancel_contact_request(
                requester=self.child_a,
                request_id=self.contact_request.pk,
            )

        self.contact_request.refresh_from_db()
        self.assertEqual(
            self.contact_request.status,
            ContactRequestStatus.REJECTED,
        )

    def test_cancel_010_inactive_requester_cannot_cancel(self):
        self.child_a.is_active = False
        self.child_a.save(update_fields=["is_active"])

        with self.assertRaises(
            ContactCancellationEligibilityError
        ):
            cancel_contact_request(
                requester=self.child_a,
                request_id=self.contact_request.pk,
            )

    def test_cancel_011_archived_family_does_not_prevent_cancellation(
        self,
    ):
        self.family_a.status = FamilyStatus.ARCHIVED
        self.family_a.archived_by = self.primary_a
        self.family_a.archived_at = timezone.now()
        self.family_a.save(
            update_fields=[
                "status",
                "archived_by",
                "archived_at",
                "updated_at",
            ]
        )

        cancel_contact_request(
            requester=self.child_a,
            request_id=self.contact_request.pk,
        )

        self.contact_request.refresh_from_db()
        self.assertEqual(
            self.contact_request.status,
            ContactRequestStatus.CANCELLED,
        )
    def test_cancel_012_qr_token_remains_used_after_cancellation(self):
        # Cerramos la request ALIAS creada por el fixture para que
        # no exista otro PENDING entre el mismo par.
        cancel_contact_request(
            requester=self.child_a,
            request_id=self.contact_request.pk,
        )

        token, raw_token = generate_discovery_token(
            child=self.child_b,
        )

        qr_request = create_contact_request_by_token(
            requester=self.child_a,
            raw_token=raw_token,
        )

        token.refresh_from_db()

        self.assertEqual(
            token.status,
            DiscoveryTokenStatus.USED,
        )
        self.assertEqual(
            token.used_by_id,
            self.child_a.pk,
        )
        self.assertIsNotNone(token.used_at)

        cancel_contact_request(
            requester=self.child_a,
            request_id=qr_request.pk,
        )

        qr_request.refresh_from_db()
        token.refresh_from_db()

        self.assertEqual(
            qr_request.status,
            ContactRequestStatus.CANCELLED,
        )
        self.assertEqual(
            qr_request.resolved_by_id,
            self.child_a.pk,
        )

        # La cancelación no restaura ni modifica el consumo.
        self.assertEqual(
            token.status,
            DiscoveryTokenStatus.USED,
        )
        self.assertEqual(
            token.used_by_id,
            self.child_a.pk,
        )
        self.assertIsNotNone(token.used_at)

        # El token sigue asociado a su única request histórica.
        self.assertEqual(
            qr_request.discovery_token_id,
            token.pk,
        )

        with self.assertRaises(
            DiscoveryTokenInvalidError
        ):
            create_contact_request_by_token(
                requester=self.child_a,
                raw_token=raw_token,
            )

        self.assertEqual(
            ContactApproval.objects.filter(
                contact_request=qr_request,
            ).count(),
            2,
        )
        self.assertFalse(
            ContactRelationship.objects.exists()
        )


class RevokeContactRelationshipTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.primary_a = User.objects.create_adult(
            email="revoke-primary-a@example.com",
            alias="revoke.primary.a",
            password="SecurePassword123!",
        )
        cls.primary_b = User.objects.create_adult(
            email="revoke-primary-b@example.com",
            alias="revoke.primary.b",
            password="SecurePassword123!",
        )
        cls.secondary_a = User.objects.create_adult(
            email="revoke-secondary@example.com",
            alias="revoke.secondary",
            password="SecurePassword123!",
        )
        cls.outsider = User.objects.create_adult(
            email="revoke-outsider@example.com",
            alias="revoke.outsider",
            password="SecurePassword123!",
        )

        cls.child_a = User.objects.create_child(
            alias="revoke.child.a",
        )
        cls.child_b = User.objects.create_child(
            alias="revoke.child.b",
        )

        cls.family_a = Family.objects.create(
            name="Revoke Family A",
            created_by=cls.primary_a,
        )
        cls.family_b = Family.objects.create(
            name="Revoke Family B",
            created_by=cls.primary_b,
        )

        for family, guardian, child in (
            (cls.family_a, cls.primary_a, cls.child_a),
            (cls.family_b, cls.primary_b, cls.child_b),
        ):
            FamilyMembership.objects.create(
                family=family,
                user=guardian,
            )
            FamilyMembership.objects.create(
                family=family,
                user=child,
            )
            GuardianRelationship.objects.create(
                family=family,
                guardian=guardian,
                child=child,
                role=GuardianRole.PRIMARY,
                created_by=guardian,
            )

        FamilyMembership.objects.create(
            family=cls.family_a,
            user=cls.secondary_a,
        )
        GuardianRelationship.objects.create(
            family=cls.family_a,
            guardian=cls.secondary_a,
            child=cls.child_a,
            role=GuardianRole.SECONDARY,
            created_by=cls.primary_a,
        )

        cls.contact_request = create_contact_request_by_alias(
            requester=cls.child_a,
            alias=cls.child_b.alias,
        )

        for guardian, child in (
            (cls.primary_a, cls.child_a),
            (cls.primary_b, cls.child_b),
        ):
            approval = ContactApproval.objects.get(
                contact_request=cls.contact_request,
                child=child,
            )
            decide_contact_request(
                guardian=guardian,
                approval_id=approval.pk,
                decision=ContactApprovalDecision.APPROVED,
            )

        cls.relationship = ContactRelationship.objects.get(
            source_request=cls.contact_request,
        )

    def _revoke(self, guardian=None):
        return revoke_contact_relationship(
            guardian=guardian or self.primary_a,
            relationship_id=self.relationship.pk,
        )

    def test_revoke_001_primary_a_revokes_relationship(self):
        result = self._revoke()

        self.relationship.refresh_from_db()

        self.assertEqual(result.pk, self.relationship.pk)
        self.assertEqual(
            self.relationship.status,
            ContactRelationshipStatus.REVOKED,
        )
        self.assertEqual(
            self.relationship.revoked_by_id,
            self.primary_a.pk,
        )
        self.assertIsNotNone(self.relationship.revoked_at)

        self.contact_request.refresh_from_db()
        self.assertEqual(
            self.contact_request.status,
            ContactRequestStatus.APPROVED,
        )
        self.assertEqual(
            self.relationship.source_request_id,
            self.contact_request.pk,
        )

    def test_revoke_002_primary_b_can_revoke(self):
        self._revoke(guardian=self.primary_b)

        self.relationship.refresh_from_db()
        self.assertEqual(
            self.relationship.revoked_by_id,
            self.primary_b.pk,
        )
        self.assertEqual(
            self.relationship.status,
            ContactRelationshipStatus.REVOKED,
        )

    def test_revoke_003_secondary_cannot_revoke(self):
        with self.assertRaises(ContactRelationshipNotFoundError):
            self._revoke(guardian=self.secondary_a)

        self.relationship.refresh_from_db()
        self.assertEqual(
            self.relationship.status,
            ContactRelationshipStatus.ACTIVE,
        )

    def test_revoke_004_unrelated_adult_cannot_revoke(self):
        with self.assertRaises(ContactRelationshipNotFoundError):
            self._revoke(guardian=self.outsider)

        self.relationship.refresh_from_db()
        self.assertEqual(
            self.relationship.status,
            ContactRelationshipStatus.ACTIVE,
        )

    def test_revoke_005_child_cannot_revoke(self):
        with self.assertRaises(ContactRevocationEligibilityError):
            self._revoke(guardian=self.child_a)

    def test_revoke_006_missing_or_invalid_id_is_not_found(self):
        for relationship_id in (uuid4(), "not-a-uuid"):
            with self.subTest(relationship_id=relationship_id):
                with self.assertRaises(
                    ContactRelationshipNotFoundError
                ):
                    revoke_contact_relationship(
                        guardian=self.primary_a,
                        relationship_id=relationship_id,
                    )

    def test_revoke_007_revocation_is_terminal(self):
        self._revoke()
        self.relationship.refresh_from_db()

        original_actor = self.relationship.revoked_by_id
        original_time = self.relationship.revoked_at

        with self.assertRaises(ContactRevocationConflictError):
            self._revoke(guardian=self.primary_b)

        self.relationship.refresh_from_db()
        self.assertEqual(
            self.relationship.revoked_by_id,
            original_actor,
        )
        self.assertEqual(
            self.relationship.revoked_at,
            original_time,
        )
        self.assertEqual(
            self.relationship.status,
            ContactRelationshipStatus.REVOKED,
        )

    def test_revoke_008_inactive_guardian_cannot_revoke(self):
        self.primary_a.is_active = False
        self.primary_a.save(update_fields=["is_active"])

        with self.assertRaises(ContactRevocationEligibilityError):
            self._revoke()

    def test_revoke_009_archived_own_family_denies_revocation(self):
        self.family_a.status = FamilyStatus.ARCHIVED
        self.family_a.archived_by = self.primary_a
        self.family_a.archived_at = timezone.now()
        self.family_a.save(
            update_fields=[
                "status",
                "archived_by",
                "archived_at",
                "updated_at",
            ]
        )

        with self.assertRaises(ContactRelationshipNotFoundError):
            self._revoke()

    def test_revoke_010_other_family_archived_does_not_block_exit(self):
        self.family_b.status = FamilyStatus.ARCHIVED
        self.family_b.archived_by = self.primary_b
        self.family_b.archived_at = timezone.now()
        self.family_b.save(
            update_fields=[
                "status",
                "archived_by",
                "archived_at",
                "updated_at",
            ]
        )

        self._revoke()

        self.relationship.refresh_from_db()
        self.assertEqual(
            self.relationship.status,
            ContactRelationshipStatus.REVOKED,
        )

    def test_revoke_011_preserves_active_blocks(self):
        block_a = ContactBlock.objects.create(
            pair=self.relationship.pair,
            origin_relationship=self.relationship,
            blocker=self.child_a,
            blocked=self.child_b,
            reason=ContactBlockReason.NO_LONGER_WANT_CONTACT,
        )

        block_b = ContactBlock.objects.create(
            pair=self.relationship.pair,
            origin_relationship=self.relationship,
            blocker=self.child_b,
            blocked=self.child_a,
            reason=ContactBlockReason.UNCOMFORTABLE,
        )

        original_blocks = {
            block.pk: (
                block.status,
                block.reason,
                block.origin_relationship_id,
                block.resolved_by_id,
                block.resolved_at,
            )
            for block in (block_a, block_b)
        }

        self._revoke()

        self.relationship.refresh_from_db()
        block_a.refresh_from_db()
        block_b.refresh_from_db()

        self.assertEqual(
            self.relationship.status,
            ContactRelationshipStatus.REVOKED,
        )

        self.assertEqual(
            ContactBlock.objects.filter(
                pair=self.relationship.pair,
            ).count(),
            2,
        )

        for block in (block_a, block_b):
            self.assertEqual(
                (
                    block.status,
                    block.reason,
                    block.origin_relationship_id,
                    block.resolved_by_id,
                    block.resolved_at,
                ),
                original_blocks[block.pk],
            )
            self.assertEqual(
                block.status,
                ContactBlockStatus.ACTIVE,
            )

        self.contact_request.refresh_from_db()
        self.assertEqual(
            self.contact_request.status,
            ContactRequestStatus.APPROVED,
        )

class BlockContactTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.primary_a = User.objects.create_adult(
            email="block-primary-a@example.com",
            alias="block.primary.a",
            password="SecurePassword123!",
        )
        cls.primary_b = User.objects.create_adult(
            email="block-primary-b@example.com",
            alias="block.primary.b",
            password="SecurePassword123!",
        )
        cls.child_a = User.objects.create_child(
            alias="block.child.a",
        )
        cls.child_b = User.objects.create_child(
            alias="block.child.b",
        )
        cls.outsider = User.objects.create_child(
            alias="block.outsider",
        )

        cls.family_a = Family.objects.create(
            name="Block Family A",
            created_by=cls.primary_a,
        )
        cls.family_b = Family.objects.create(
            name="Block Family B",
            created_by=cls.primary_b,
        )

        for family, guardian, child in (
            (cls.family_a, cls.primary_a, cls.child_a),
            (cls.family_b, cls.primary_b, cls.child_b),
        ):
            FamilyMembership.objects.create(
                family=family,
                user=guardian,
            )
            FamilyMembership.objects.create(
                family=family,
                user=child,
            )
            GuardianRelationship.objects.create(
                family=family,
                guardian=guardian,
                child=child,
                role=GuardianRole.PRIMARY,
                created_by=guardian,
            )

        cls.contact_request = create_contact_request_by_alias(
            requester=cls.child_a,
            alias=cls.child_b.alias,
        )

        for guardian, child in (
            (cls.primary_a, cls.child_a),
            (cls.primary_b, cls.child_b),
        ):
            approval = ContactApproval.objects.get(
                contact_request=cls.contact_request,
                child=child,
            )
            decide_contact_request(
                guardian=guardian,
                approval_id=approval.pk,
                decision=ContactApprovalDecision.APPROVED,
            )

        cls.relationship = ContactRelationship.objects.get(
            source_request=cls.contact_request,
        )

    def _block(self, blocker=None, reason=None):
        kwargs = {
            "blocker": blocker or self.child_a,
            "relationship_id": self.relationship.pk,
        }
        if reason is not None:
            kwargs["reason"] = reason
        return block_contact(**kwargs)

    def test_block_001_child_creates_active_block(self):
        block = self._block(
            reason=ContactBlockReason.UNCOMFORTABLE,
        )

        self.assertEqual(block.pair_id, self.relationship.pair_id)
        self.assertEqual(
            block.origin_relationship_id,
            self.relationship.pk,
        )
        self.assertEqual(block.blocker_id, self.child_a.pk)
        self.assertEqual(block.blocked_id, self.child_b.pk)
        self.assertEqual(block.status, ContactBlockStatus.ACTIVE)
        self.assertEqual(
            block.reason,
            ContactBlockReason.UNCOMFORTABLE,
        )
        self.assertIsNone(block.resolved_by_id)
        self.assertIsNone(block.resolved_at)

    def test_block_002_uses_default_reason(self):
        block = self._block()

        self.assertEqual(
            block.reason,
            ContactBlockReason.NOT_SPECIFIED,
        )

    def test_block_003_rejects_duplicate_active_direction(self):
        original = self._block(
            reason=ContactBlockReason.UNCOMFORTABLE,
        )

        with self.assertRaises(ContactBlockConflictError):
            self._block(
                reason=ContactBlockReason.OTHER,
            )

        original.refresh_from_db()

        self.assertEqual(ContactBlock.objects.count(), 1)
        self.assertEqual(
            original.reason,
            ContactBlockReason.UNCOMFORTABLE,
        )
        self.assertEqual(
            original.status,
            ContactBlockStatus.ACTIVE,
        )

    def test_block_004_allows_independent_reciprocal_block(self):
        block_a = self._block(blocker=self.child_a)
        block_b = self._block(
            blocker=self.child_b,
            reason=ContactBlockReason.NO_LONGER_WANT_CONTACT,
        )

        self.assertNotEqual(block_a.pk, block_b.pk)
        self.assertEqual(ContactBlock.objects.count(), 2)
        self.assertEqual(
            ContactBlock.objects.filter(
                status=ContactBlockStatus.ACTIVE,
            ).count(),
            2,
        )
        self.assertEqual(block_a.blocker_id, block_b.blocked_id)
        self.assertEqual(block_a.blocked_id, block_b.blocker_id)

    def test_block_005_unrelated_child_cannot_block(self):
        with self.assertRaises(ContactBlockNotFoundError):
            self._block(blocker=self.outsider)

        self.assertFalse(ContactBlock.objects.exists())

    def test_block_006_adult_cannot_block(self):
        with self.assertRaises(ContactBlockEligibilityError):
            self._block(blocker=self.primary_a)

        self.assertFalse(ContactBlock.objects.exists())

    def test_block_007_inactive_child_cannot_block(self):
        self.child_a.is_active = False
        self.child_a.save(update_fields=["is_active"])

        with self.assertRaises(ContactBlockEligibilityError):
            self._block()

        self.assertFalse(ContactBlock.objects.exists())

    def test_block_008_rejects_invalid_reason(self):
        with self.assertRaises(ContactBlockReasonInvalidError):
            self._block(reason="INVALID_REASON")

        self.assertFalse(ContactBlock.objects.exists())

    def test_block_009_revoked_relationship_cannot_be_blocked(self):
        revoke_contact_relationship(
            guardian=self.primary_a,
            relationship_id=self.relationship.pk,
        )

        with self.assertRaises(ContactBlockConflictError):
            self._block()

        self.assertFalse(ContactBlock.objects.exists())

    def test_block_010_does_not_modify_relationship_or_request(self):
        block = self._block()

        self.relationship.refresh_from_db()
        self.contact_request.refresh_from_db()

        self.assertEqual(
            self.relationship.status,
            ContactRelationshipStatus.ACTIVE,
        )
        self.assertIsNone(self.relationship.revoked_by_id)
        self.assertIsNone(self.relationship.revoked_at)
        self.assertEqual(
            self.contact_request.status,
            ContactRequestStatus.APPROVED,
        )
        self.assertEqual(
            block.origin_relationship_id,
            self.relationship.pk,
        )

    def test_block_011_archived_family_does_not_prevent_blocking(self):
        self.family_a.status = FamilyStatus.ARCHIVED
        self.family_a.archived_by = self.primary_a
        self.family_a.archived_at = timezone.now()
        self.family_a.save(
            update_fields=[
                "status",
                "archived_by",
                "archived_at",
                "updated_at",
            ]
        )

        block = self._block()

        self.assertEqual(
            block.status,
            ContactBlockStatus.ACTIVE,
        )
        self.assertEqual(
            block.blocker_id,
            self.child_a.pk,
        )

    def test_block_012_inactive_target_does_not_prevent_blocking(self):
        self.child_b.is_active = False
        self.child_b.save(update_fields=["is_active"])

        block = self._block()

        self.assertEqual(
            block.status,
            ContactBlockStatus.ACTIVE,
        )
        self.assertEqual(
            block.blocked_id,
            self.child_b.pk,
        )

    def test_block_013_missing_or_invalid_relationship_is_not_found(self):
        for relationship_id in (
            uuid4(),
            "not-a-uuid",
        ):
            with self.subTest(relationship_id=relationship_id):
                with self.assertRaises(
                    ContactBlockNotFoundError
                ):
                    block_contact(
                        blocker=self.child_a,
                        relationship_id=relationship_id,
                    )

        self.assertFalse(ContactBlock.objects.exists())

    def test_block_014_resolved_block_allows_new_block(self):
        original = self._block(
            reason=ContactBlockReason.UNCOMFORTABLE,
        )

        original.status = ContactBlockStatus.RESOLVED
        original.resolved_by = self.primary_a
        original.resolved_at = timezone.now()
        original.save(
            update_fields=[
                "status",
                "resolved_by",
                "resolved_at",
                "updated_at",
            ]
        )

        original_resolved_at = original.resolved_at

        new_block = self._block(
            reason=ContactBlockReason.NO_LONGER_WANT_CONTACT,
        )

        original.refresh_from_db()

        self.assertNotEqual(original.pk, new_block.pk)
        self.assertEqual(
            original.status,
            ContactBlockStatus.RESOLVED,
        )
        self.assertEqual(
            original.reason,
            ContactBlockReason.UNCOMFORTABLE,
        )
        self.assertEqual(
            original.resolved_by_id,
            self.primary_a.pk,
        )
        self.assertEqual(
            original.resolved_at,
            original_resolved_at,
        )

        self.assertEqual(
            new_block.status,
            ContactBlockStatus.ACTIVE,
        )
        self.assertEqual(
            new_block.reason,
            ContactBlockReason.NO_LONGER_WANT_CONTACT,
        )

        self.assertEqual(
            ContactBlock.objects.filter(
                blocker=self.child_a,
                blocked=self.child_b,
            ).count(),
            2,
        )
        self.assertEqual(
            ContactBlock.objects.filter(
                blocker=self.child_a,
                blocked=self.child_b,
                status=ContactBlockStatus.ACTIVE,
            ).count(),
            1,
        )

    def test_block_015_accepts_every_defined_reason(self):
        for reason in ContactBlockReason.values:
            with self.subTest(reason=reason):
                block = self._block(reason=reason)

                self.assertEqual(block.reason, reason)
                self.assertEqual(
                    block.status,
                    ContactBlockStatus.ACTIVE,
                )

                # Dejamos el bloqueo como histórico para poder
                # probar el siguiente motivo dentro del mismo caso.
                block.status = ContactBlockStatus.RESOLVED
                block.resolved_by = self.primary_a
                block.resolved_at = timezone.now()
                block.save(
                    update_fields=[
                        "status",
                        "resolved_by",
                        "resolved_at",
                        "updated_at",
                    ]
                )

        self.assertEqual(
            ContactBlock.objects.count(),
            len(ContactBlockReason.values),
        )
        self.assertFalse(
            ContactBlock.objects.filter(
                status=ContactBlockStatus.ACTIVE,
            ).exists()
        )


class ResolveContactBlockTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        # Reutilizamos la preparación de BlockContactTests,
        # pero no heredamos sus métodos de test.
        BlockContactTests.setUpTestData.__func__(cls)

        cls.block = block_contact(
            blocker=cls.child_a,
            relationship_id=cls.relationship.pk,
            reason=ContactBlockReason.UNCOMFORTABLE,
        )

        cls.secondary_a = User.objects.create_adult(
            email="resolve-secondary@example.com",
            alias="resolve.secondary",
            password="SecurePassword123!",
        )

        FamilyMembership.objects.create(
            family=cls.family_a,
            user=cls.secondary_a,
        )
        GuardianRelationship.objects.create(
            family=cls.family_a,
            guardian=cls.secondary_a,
            child=cls.child_a,
            role=GuardianRole.SECONDARY,
            created_by=cls.primary_a,
        )

        cls.outsider_adult = User.objects.create_adult(
            email="resolve-outsider@example.com",
            alias="resolve.outsider",
            password="SecurePassword123!",
        )

    def _resolve(self, guardian=None, block_id=None):
        return resolve_contact_block(
            guardian=guardian or self.primary_a,
            block_id=block_id or self.block.pk,
        )

    def test_resolve_001_primary_resolves_own_child_block(self):
        result = self._resolve()

        self.block.refresh_from_db()

        self.assertEqual(result.pk, self.block.pk)
        self.assertEqual(
            self.block.status,
            ContactBlockStatus.RESOLVED,
        )
        self.assertEqual(
            self.block.resolved_by_id,
            self.primary_a.pk,
        )
        self.assertIsNotNone(self.block.resolved_at)
        self.assertEqual(
            self.block.reason,
            ContactBlockReason.UNCOMFORTABLE,
        )

        self.relationship.refresh_from_db()
        self.contact_request.refresh_from_db()

        self.assertEqual(
            self.relationship.status,
            ContactRelationshipStatus.ACTIVE,
        )
        self.assertEqual(
            self.contact_request.status,
            ContactRequestStatus.APPROVED,
        )
        self.assertEqual(
            self.block.origin_relationship_id,
            self.relationship.pk,
        )

    def test_resolve_002_other_side_primary_cannot_resolve(self):
        with self.assertRaises(
            ContactBlockResolutionNotFoundError
        ):
            self._resolve(guardian=self.primary_b)

        self.block.refresh_from_db()

        self.assertEqual(
            self.block.status,
            ContactBlockStatus.ACTIVE,
        )
        self.assertIsNone(self.block.resolved_by_id)
        self.assertIsNone(self.block.resolved_at)

    def test_resolve_003_secondary_cannot_resolve(self):
        with self.assertRaises(
            ContactBlockResolutionEligibilityError
        ):
            self._resolve(guardian=self.secondary_a)

        self.block.refresh_from_db()

        self.assertEqual(
            self.block.status,
            ContactBlockStatus.ACTIVE,
        )

    def test_resolve_004_unrelated_adult_cannot_resolve(self):
        with self.assertRaises(
            ContactBlockResolutionNotFoundError
        ):
            self._resolve(guardian=self.outsider_adult)

        self.block.refresh_from_db()

        self.assertEqual(
            self.block.status,
            ContactBlockStatus.ACTIVE,
        )

    def test_resolve_005_child_cannot_resolve(self):
        with self.assertRaises(
            ContactBlockResolutionEligibilityError
        ):
            self._resolve(guardian=self.child_a)

        self.block.refresh_from_db()

        self.assertEqual(
            self.block.status,
            ContactBlockStatus.ACTIVE,
        )

    def test_resolve_006_resolution_is_terminal(self):
        self._resolve()

        self.block.refresh_from_db()

        original_actor = self.block.resolved_by_id
        original_time = self.block.resolved_at
        original_reason = self.block.reason

        with self.assertRaises(
            ContactBlockResolutionConflictError
        ):
            self._resolve()

        self.block.refresh_from_db()

        self.assertEqual(
            self.block.status,
            ContactBlockStatus.RESOLVED,
        )
        self.assertEqual(
            self.block.resolved_by_id,
            original_actor,
        )
        self.assertEqual(
            self.block.resolved_at,
            original_time,
        )
        self.assertEqual(
            self.block.reason,
            original_reason,
        )
        self.assertEqual(ContactBlock.objects.count(), 1)

    def test_resolve_007_missing_or_invalid_id_is_not_found(self):
        for block_id in (uuid4(), "not-a-uuid"):
            with self.subTest(block_id=block_id):
                with self.assertRaises(
                    ContactBlockResolutionNotFoundError
                ):
                    resolve_contact_block(
                        guardian=self.primary_a,
                        block_id=block_id,
                    )

        self.block.refresh_from_db()

        self.assertEqual(
            self.block.status,
            ContactBlockStatus.ACTIVE,
        )

    def test_resolve_008_preserves_approved_request_and_approvals(self):
        self._resolve()

        self.contact_request.refresh_from_db()
        self.relationship.refresh_from_db()

        self.assertEqual(
            self.contact_request.status,
            ContactRequestStatus.APPROVED,
        )
        self.assertEqual(
            ContactApproval.objects.filter(
                contact_request=self.contact_request,
                decision=ContactApprovalDecision.APPROVED,
            ).count(),
            2,
        )
        self.assertEqual(
            self.relationship.status,
            ContactRelationshipStatus.ACTIVE,
        )
        self.assertIsNone(self.relationship.revoked_by_id)
        self.assertIsNone(self.relationship.revoked_at)

    def test_resolve_009_archived_own_family_denies_resolution(self):
        self.family_a.status = FamilyStatus.ARCHIVED
        self.family_a.archived_by = self.primary_a
        self.family_a.archived_at = timezone.now()
        self.family_a.save(
            update_fields=[
                "status",
                "archived_by",
                "archived_at",
                "updated_at",
            ]
        )

        with self.assertRaises(
            ContactBlockResolutionNotFoundError
        ):
            self._resolve()

        self.block.refresh_from_db()
        self.assertEqual(
            self.block.status,
            ContactBlockStatus.ACTIVE,
        )
        self.assertIsNone(self.block.resolved_by_id)
        self.assertIsNone(self.block.resolved_at)

    def test_resolve_010_inactive_blocker_denies_resolution(self):
        self.child_a.is_active = False
        self.child_a.save(update_fields=["is_active"])

        with self.assertRaises(
            ContactBlockResolutionEligibilityError
        ):
            self._resolve()

        self.block.refresh_from_db()
        self.assertEqual(
            self.block.status,
            ContactBlockStatus.ACTIVE,
        )

    def test_resolve_011_inactive_guardian_denies_resolution(self):
        self.primary_a.is_active = False
        self.primary_a.save(update_fields=["is_active"])

        with self.assertRaises(
            ContactBlockResolutionEligibilityError
        ):
            self._resolve()

        self.block.refresh_from_db()
        self.assertEqual(
            self.block.status,
            ContactBlockStatus.ACTIVE,
        )

    def test_resolve_012_other_family_archived_does_not_prevent_resolution(self):
        self.family_b.status = FamilyStatus.ARCHIVED
        self.family_b.archived_by = self.primary_b
        self.family_b.archived_at = timezone.now()
        self.family_b.save(
            update_fields=[
                "status",
                "archived_by",
                "archived_at",
                "updated_at",
            ]
        )

        self._resolve()

        self.block.refresh_from_db()
        self.assertEqual(
            self.block.status,
            ContactBlockStatus.RESOLVED,
        )
        self.assertEqual(
            self.block.resolved_by_id,
            self.primary_a.pk,
        )

    def test_resolve_013_revoked_relationship_remains_revoked(self):
        revoke_contact_relationship(
            guardian=self.primary_a,
            relationship_id=self.relationship.pk,
        )

        self.relationship.refresh_from_db()
        original_revoked_by = self.relationship.revoked_by_id
        original_revoked_at = self.relationship.revoked_at

        self._resolve()

        self.block.refresh_from_db()
        self.relationship.refresh_from_db()
        self.contact_request.refresh_from_db()

        self.assertEqual(
            self.block.status,
            ContactBlockStatus.RESOLVED,
        )
        self.assertEqual(
            self.relationship.status,
            ContactRelationshipStatus.REVOKED,
        )
        self.assertEqual(
            self.relationship.revoked_by_id,
            original_revoked_by,
        )
        self.assertEqual(
            self.relationship.revoked_at,
            original_revoked_at,
        )
        self.assertEqual(
            self.contact_request.status,
            ContactRequestStatus.APPROVED,
        )

    def test_resolve_014_preserves_reciprocal_block(self):
        reciprocal = block_contact(
            blocker=self.child_b,
            relationship_id=self.relationship.pk,
            reason=ContactBlockReason.NO_LONGER_WANT_CONTACT,
        )

        self._resolve()

        self.block.refresh_from_db()
        reciprocal.refresh_from_db()
        self.relationship.refresh_from_db()

        self.assertEqual(
            self.block.status,
            ContactBlockStatus.RESOLVED,
        )
        self.assertEqual(
            self.block.resolved_by_id,
            self.primary_a.pk,
        )

        self.assertEqual(
            reciprocal.status,
            ContactBlockStatus.ACTIVE,
        )
        self.assertEqual(
            reciprocal.blocker_id,
            self.child_b.pk,
        )
        self.assertEqual(
            reciprocal.blocked_id,
            self.child_a.pk,
        )
        self.assertEqual(
            reciprocal.reason,
            ContactBlockReason.NO_LONGER_WANT_CONTACT,
        )
        self.assertIsNone(reciprocal.resolved_by_id)
        self.assertIsNone(reciprocal.resolved_at)

        self.assertEqual(
            ContactBlock.objects.filter(
                pair=self.relationship.pair,
            ).count(),
            2,
        )
        self.assertEqual(
            ContactBlock.objects.filter(
                pair=self.relationship.pair,
                status=ContactBlockStatus.ACTIVE,
            ).count(),
            1,
        )
        self.assertEqual(
            self.relationship.status,
            ContactRelationshipStatus.ACTIVE,
        )


class CanCommunicateTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        BlockContactTests.setUpTestData.__func__(cls)

    def _assert_communication(self, expected):
        for child_a, child_b in (
            (self.child_a, self.child_b),
            (self.child_b, self.child_a),
        ):
            relationship = (
                get_current_communication_relationship(
                    child_a=child_a,
                    child_b=child_b,
                )
            )

            self.assertIs(
                can_communicate(
                    child_a=child_a,
                    child_b=child_b,
                ),
                expected,
            )

            if expected:
                self.assertIsInstance(
                    relationship,
                    ContactRelationship,
                )
                self.assertEqual(
                    relationship.status,
                    ContactRelationshipStatus.ACTIVE,
                )
            else:
                self.assertIsNone(relationship)

    def test_communication_001_active_relationship_allows_both_directions(self):
        self._assert_communication(True)

    def test_communication_002_same_or_invalid_identity_denied(self):
        self.assertFalse(
            can_communicate(
                child_a=self.child_a,
                child_b=self.child_a,
            )
        )
        self.assertFalse(
            can_communicate(
                child_a=self.child_a,
                child_b=None,
            )
        )
        self.assertFalse(
            can_communicate(
                child_a=self.child_a,
                child_b=User(),
            )
        )
        self.assertFalse(
            can_communicate(
                child_a=self.primary_a,
                child_b=self.child_b,
            )
        )

    def test_communication_003_unrelated_child_denied(self):
        self.assertFalse(
            can_communicate(
                child_a=self.child_a,
                child_b=self.outsider,
            )
        )

    def test_communication_004_approved_request_without_relationship_denied(self):
        # Simulamos una inconsistencia histórica: la solicitud
        # está aprobada, pero ya no existe su relación.
        self.relationship.delete()

        self.contact_request.refresh_from_db()

        self.assertEqual(
            self.contact_request.status,
            ContactRequestStatus.APPROVED,
        )
        self._assert_communication(False)

    def test_communication_005_block_denies_both_directions(self):
        block_contact(
            blocker=self.child_a,
            relationship_id=self.relationship.pk,
            reason=ContactBlockReason.UNCOMFORTABLE,
        )

        self._assert_communication(False)

        self.relationship.refresh_from_db()
        self.assertEqual(
            self.relationship.status,
            ContactRelationshipStatus.ACTIVE,
        )

    def test_communication_006_resolving_only_block_restores_authorization(self):
        block = block_contact(
            blocker=self.child_a,
            relationship_id=self.relationship.pk,
        )

        self._assert_communication(False)

        resolve_contact_block(
            guardian=self.primary_a,
            block_id=block.pk,
        )

        self._assert_communication(True)

    def test_communication_007_reciprocal_block_remains_effective(self):
        block_a = block_contact(
            blocker=self.child_a,
            relationship_id=self.relationship.pk,
        )
        block_contact(
            blocker=self.child_b,
            relationship_id=self.relationship.pk,
        )

        resolve_contact_block(
            guardian=self.primary_a,
            block_id=block_a.pk,
        )

        self._assert_communication(False)

    def test_communication_008_revoked_relationship_denied(self):
        revoke_contact_relationship(
            guardian=self.primary_a,
            relationship_id=self.relationship.pk,
        )

        self._assert_communication(False)

        self.relationship.refresh_from_db()
        self.assertEqual(
            self.relationship.status,
            ContactRelationshipStatus.REVOKED,
        )

    def test_communication_009_inactive_child_a_denied(self):
        # Actualizamos directamente la DB para comprobar que
        # can_communicate no confía en la instancia recibida.
        User.objects.filter(pk=self.child_a.pk).update(
            is_active=False,
        )

        self._assert_communication(False)

    def test_communication_010_inactive_child_b_denied(self):
        User.objects.filter(pk=self.child_b.pk).update(
            is_active=False,
        )

        self._assert_communication(False)

    def test_communication_011_archived_family_a_denied(self):
        self.family_a.status = FamilyStatus.ARCHIVED
        self.family_a.archived_by = self.primary_a
        self.family_a.archived_at = timezone.now()
        self.family_a.save(
            update_fields=[
                "status",
                "archived_by",
                "archived_at",
                "updated_at",
            ]
        )

        self._assert_communication(False)

    def test_communication_012_archived_family_b_denied(self):
        self.family_b.status = FamilyStatus.ARCHIVED
        self.family_b.archived_by = self.primary_b
        self.family_b.archived_at = timezone.now()
        self.family_b.save(
            update_fields=[
                "status",
                "archived_by",
                "archived_at",
                "updated_at",
            ]
        )

        self._assert_communication(False)

    def test_communication_013_inactive_primary_denied(self):
        User.objects.filter(pk=self.primary_a.pk).update(
            is_active=False,
        )

        self._assert_communication(False)

    def test_communication_014_is_read_only(self):
        # Capturamos el SQL real para comprobar que la consulta
        # no crea pares ni modifica solicitudes, relaciones
        # o bloqueos.
        with CaptureQueriesContext(connection) as queries:
            self._assert_communication(True)

        write_statements = {
            "INSERT",
            "UPDATE",
            "DELETE",
            "CREATE",
            "ALTER",
            "DROP",
            "TRUNCATE",
        }

        for query in queries:
            sql = query["sql"].lstrip()
            first_word = sql.split(None, 1)[0].upper()

            self.assertNotIn(
                first_word,
                write_statements,
                msg=f"can_communicate ejecutó una escritura: {sql}",
            )

        self.assertEqual(ContactPair.objects.count(), 1)
        self.assertEqual(ContactRequest.objects.count(), 1)
        self.assertEqual(ContactRelationship.objects.count(), 1)
        self.assertFalse(ContactBlock.objects.exists())

    def test_communication_015_removed_child_membership_denied(self):
        FamilyMembership.objects.filter(
            family=self.family_a,
            user=self.child_a,
        ).update(status=MembershipStatus.REMOVED)

        self._assert_communication(False)

    def test_communication_016_removed_primary_membership_denied(self):
        FamilyMembership.objects.filter(
            family=self.family_a,
            user=self.primary_a,
        ).update(status=MembershipStatus.REMOVED)

        self._assert_communication(False)

    def test_communication_017_revoked_primary_relationship_denied(self):
        GuardianRelationship.objects.filter(
            family=self.family_a,
            guardian=self.primary_a,
            child=self.child_a,
            role=GuardianRole.PRIMARY,
            status=GuardianRelationshipStatus.ACTIVE,
        ).update(
            status=GuardianRelationshipStatus.REVOKED,
            revoked_by=self.primary_a,
            revoked_at=timezone.now(),
        )

        self._assert_communication(False)

    def test_communication_018_secondary_without_primary_denied(self):
        # Simulamos la pérdida del rol PRIMARY. El modelo permite
        # este estado, aunque el flujo de Families normalmente
        # debe mantener una supervisión válida.
        GuardianRelationship.objects.filter(
            family=self.family_a,
            guardian=self.primary_a,
            child=self.child_a,
            status=GuardianRelationshipStatus.ACTIVE,
        ).update(role=GuardianRole.SECONDARY)

        self._assert_communication(False)

    def test_communication_019_alternative_valid_supervision_allows(self):
        alternative_guardian = User.objects.create_adult(
            email="communication-alternative@example.com",
            alias="communication.alternative",
            password="SecurePassword123!",
        )

        alternative_family = Family.objects.create(
            name="Communication Alternative Family",
            created_by=alternative_guardian,
        )

        FamilyMembership.objects.create(
            family=alternative_family,
            user=alternative_guardian,
        )
        FamilyMembership.objects.create(
            family=alternative_family,
            user=self.child_a,
        )

        GuardianRelationship.objects.create(
            family=alternative_family,
            guardian=alternative_guardian,
            child=self.child_a,
            role=GuardianRole.PRIMARY,
            created_by=alternative_guardian,
        )

        # La supervisión original deja de estar vigente.
        GuardianRelationship.objects.filter(
            family=self.family_a,
            guardian=self.primary_a,
            child=self.child_a,
            role=GuardianRole.PRIMARY,
            status=GuardianRelationshipStatus.ACTIVE,
        ).update(
            status=GuardianRelationshipStatus.REVOKED,
            revoked_by=self.primary_a,
            revoked_at=timezone.now(),
        )

        # La estructura alternativa mantiene la autorización.
        self._assert_communication(True)

        # Si también se pierde esa estructura, debe denegarse.
        FamilyMembership.objects.filter(
            family=alternative_family,
            user=self.child_a,
        ).update(status=MembershipStatus.REMOVED)

        self._assert_communication(False)

    def test_communication_020_memberships_must_match_relationship_family(self):
        # El CHILD y el guardian tienen membresías activas
        # en otra Family, pero no en la Family de su relación
        # PRIMARY. Eso no constituye supervisión válida.
        FamilyMembership.objects.filter(
            family=self.family_a,
            user=self.primary_a,
        ).update(status=MembershipStatus.REMOVED)

        FamilyMembership.objects.filter(
            family=self.family_a,
            user=self.child_a,
        ).update(status=MembershipStatus.REMOVED)

        FamilyMembership.objects.create(
            family=self.family_b,
            user=self.primary_a,
        )
        FamilyMembership.objects.create(
            family=self.family_b,
            user=self.child_a,
        )

        self._assert_communication(False)


class AuthorizedDiscoveryTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        BlockContactTests.setUpTestData.__func__(cls)

    def test_discovery_001_alias_exact_and_normalized(self):
        target = discover_contact_by_alias(
            requester=self.child_a,
            alias=f"  {self.child_b.alias.upper()}  ",
        )

        self.assertEqual(target.pk, self.child_b.pk)

        with self.assertRaises(ContactDiscoveryNotFoundError):
            discover_contact_by_alias(
                requester=self.child_a,
                alias=self.child_b.alias[:5],
            )

    def test_discovery_002_unavailable_targets_are_neutral(self):
        cases = (
            "alias.inexistente",
            self.primary_b.alias,
            self.outsider.alias,
            self.child_a.alias,
        )

        for alias in cases:
            with self.subTest(alias=alias):
                with self.assertRaises(
                    ContactDiscoveryNotFoundError
                ):
                    discover_contact_by_alias(
                        requester=self.child_a,
                        alias=alias,
                    )

    def test_discovery_003_inactive_target_is_unavailable(self):
        User.objects.filter(pk=self.child_b.pk).update(
            is_active=False,
        )

        with self.assertRaises(ContactDiscoveryNotFoundError):
            discover_contact_by_alias(
                requester=self.child_a,
                alias=self.child_b.alias,
            )

    def test_discovery_004_requester_requires_valid_supervision(self):
        User.objects.filter(pk=self.child_a.pk).update(
            is_active=False,
        )

        with self.assertRaises(ContactRequestEligibilityError):
            discover_contact_by_alias(
                requester=self.child_a,
                alias=self.child_b.alias,
            )

    def test_discovery_005_archived_requester_family_denied(self):
        self.family_a.status = FamilyStatus.ARCHIVED
        self.family_a.archived_by = self.primary_a
        self.family_a.archived_at = timezone.now()
        self.family_a.save(
            update_fields=[
                "status",
                "archived_by",
                "archived_at",
                "updated_at",
            ]
        )

        with self.assertRaises(ContactRequestEligibilityError):
            discover_contact_by_alias(
                requester=self.child_a,
                alias=self.child_b.alias,
            )

    def test_discovery_006_block_hides_both_directions(self):
        block_contact(
            blocker=self.child_a,
            relationship_id=self.relationship.pk,
            reason=ContactBlockReason.UNCOMFORTABLE,
        )

        for requester, alias in (
            (self.child_a, self.child_b.alias),
            (self.child_b, self.child_a.alias),
        ):
            with self.subTest(requester=requester.pk):
                with self.assertRaises(
                    ContactDiscoveryNotFoundError
                ):
                    discover_contact_by_alias(
                        requester=requester,
                        alias=alias,
                    )

    def test_discovery_007_revocation_does_not_remove_block(self):
        block_contact(
            blocker=self.child_a,
            relationship_id=self.relationship.pk,
        )

        revoke_contact_relationship(
            guardian=self.primary_a,
            relationship_id=self.relationship.pk,
        )

        with self.assertRaises(ContactDiscoveryNotFoundError):
            discover_contact_by_alias(
                requester=self.child_b,
                alias=self.child_a.alias,
            )

    def test_discovery_008_qr_resolution_does_not_consume_token(self):
        token, raw_token = generate_discovery_token(
            child=self.child_b,
        )

        target = discover_contact_by_token(
            requester=self.child_a,
            raw_token=raw_token,
        )

        self.assertEqual(target.pk, self.child_b.pk)

        token.refresh_from_db()
        self.assertEqual(
            token.status,
            DiscoveryTokenStatus.ISSUED,
        )
        self.assertIsNone(token.used_by_id)
        self.assertIsNone(token.used_at)

        # Resolver varias veces no consume el QR.
        second = discover_contact_by_token(
            requester=self.child_a,
            raw_token=raw_token,
        )
        self.assertEqual(second.pk, self.child_b.pk)

        token.refresh_from_db()
        self.assertEqual(
            token.status,
            DiscoveryTokenStatus.ISSUED,
        )

    def test_discovery_009_qr_self_and_block_are_neutral(self):
        token, raw_token = generate_discovery_token(
            child=self.child_b,
        )

        with self.assertRaises(DiscoveryTokenInvalidError):
            discover_contact_by_token(
                requester=self.child_b,
                raw_token=raw_token,
            )

        block_contact(
            blocker=self.child_a,
            relationship_id=self.relationship.pk,
        )

        with self.assertRaises(DiscoveryTokenInvalidError):
            discover_contact_by_token(
                requester=self.child_a,
                raw_token=raw_token,
            )

        # El rechazo de discovery no consume ni revoca el token.
        token.refresh_from_db()
        self.assertEqual(
            token.status,
            DiscoveryTokenStatus.ISSUED,
        )
        self.assertIsNone(token.used_by_id)
        self.assertIsNone(token.used_at)

    def test_discovery_010_queries_do_not_create_contact_data(self):
        initial_pairs = ContactPair.objects.count()
        initial_requests = ContactRequest.objects.count()
        initial_blocks = ContactBlock.objects.count()

        discover_contact_by_alias(
            requester=self.child_a,
            alias=self.child_b.alias,
        )

        token, raw_token = generate_discovery_token(
            child=self.child_b,
        )

        discover_contact_by_token(
            requester=self.child_a,
            raw_token=raw_token,
        )

        self.assertEqual(ContactPair.objects.count(), initial_pairs)
        self.assertEqual(
            ContactRequest.objects.count(),
            initial_requests,
        )
        self.assertEqual(
            ContactBlock.objects.count(),
            initial_blocks,
        )

        token.refresh_from_db()
        self.assertEqual(
            token.status,
            DiscoveryTokenStatus.ISSUED,
        )
