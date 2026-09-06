from datetime import timedelta

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models.deletion import ProtectedError
from django.test import TestCase
from django.utils import timezone

from modules.accounts.models import User
from modules.contacts.models import ContactPair
from modules.contacts.models import (
    ContactBlock,
    ContactBlockReason,
    ContactBlockStatus,
    ContactRelationship,
    ContactRelationshipStatus,
)
from modules.contacts.models import (
    ContactApproval,
    ContactApprovalDecision,
    ContactDiscoveryToken,
    ContactRequest,
    ContactRequestStatus,
    DiscoveryMethod,
    DiscoveryTokenStatus,
)


class ContactPairModelTests(TestCase):
    """
    Tests estructurales de ContactPair.

    La elegibilidad operacional de un CHILD (is_active, Family,
    Membership, PRIMARY, etc.) pertenece a services y no a este
    modelo histórico.
    """

    def setUp(self):
        self.child_one = User.objects.create_child(
            alias="child_one",
        )
        self.child_two = User.objects.create_child(
            alias="child_two",
        )
        self.adult = User.objects.create_adult(
            email="adult@example.com",
            alias="adult_one",
            password="SecurePassword123!",
        )

        # ContactPair exige representación canónica:
        # child_a UUID < child_b UUID.
        self.child_a, self.child_b = sorted(
            (self.child_one, self.child_two),
            key=lambda user: user.id,
        )

    def create_valid_pair(self) -> ContactPair:
        return ContactPair.objects.create(
            child_a=self.child_a,
            child_b=self.child_b,
        )

    def test_mod_001_allows_two_distinct_children_in_canonical_order(self):
        pair = ContactPair(
            child_a=self.child_a,
            child_b=self.child_b,
        )

        pair.full_clean()
        pair.save()

        self.assertTrue(
            ContactPair.objects.filter(
                pk=pair.pk,
                child_a=self.child_a,
                child_b=self.child_b,
            ).exists()
        )

    def test_mod_002_string_representation_contains_both_children(self):
        pair = self.create_valid_pair()

        self.assertEqual(
            str(pair),
            f"{self.child_a} ↔ {self.child_b}",
        )

    def test_mod_003_rejects_adult_as_child_a(self):
        pair = ContactPair(
            child_a=self.adult,
            child_b=self.child_b,
        )

        with self.assertRaises(ValidationError) as context:
            pair.full_clean()

        self.assertIn(
            "child_a",
            context.exception.message_dict,
        )

    def test_mod_004_rejects_adult_as_child_b(self):
        pair = ContactPair(
            child_a=self.child_a,
            child_b=self.adult,
        )

        with self.assertRaises(ValidationError) as context:
            pair.full_clean()

        self.assertIn(
            "child_b",
            context.exception.message_dict,
        )

    def test_mod_005_rejects_same_child_on_both_sides(self):
        pair = ContactPair(
            child_a=self.child_a,
            child_b=self.child_a,
        )

        with self.assertRaises(ValidationError):
            pair.full_clean()

    def test_mod_006_database_rejects_non_canonical_order(self):
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                ContactPair.objects.create(
                    child_a=self.child_b,
                    child_b=self.child_a,
                )

    def test_mod_007_database_rejects_duplicate_pair(self):
        self.create_valid_pair()

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                ContactPair.objects.create(
                    child_a=self.child_a,
                    child_b=self.child_b,
                )

    def test_mod_008_child_a_is_protected_from_deletion(self):
        self.create_valid_pair()

        with self.assertRaises(ProtectedError):
            self.child_a.delete()

    def test_mod_009_child_b_is_protected_from_deletion(self):
        self.create_valid_pair()

        with self.assertRaises(ProtectedError):
            self.child_b.delete()

    def test_mod_010_inactive_child_does_not_invalidate_historical_pair(self):
        self.child_a.is_active = False
        self.child_a.save(
            update_fields=["is_active"],
        )

        pair = ContactPair(
            child_a=self.child_a,
            child_b=self.child_b,
        )

        pair.full_clean()
        pair.save()

        self.assertTrue(
            ContactPair.objects.filter(
                pk=pair.pk,
            ).exists()
        )


class ContactDiscoveryTokenModelTests(TestCase):
    def setUp(self):
        self.child = User.objects.create_child(
            alias="token_child",
        )
        self.other_child = User.objects.create_child(
            alias="token_other",
        )
        self.adult = User.objects.create_adult(
            email="token-adult@example.com",
            alias="token_adult",
            password="SecurePassword123!",
        )

    def create_issued_token(
        self,
        *,
        child=None,
        token_hash="a" * 64,
    ) -> ContactDiscoveryToken:
        return ContactDiscoveryToken.objects.create(
            child=child or self.child,
            token_hash=token_hash,
            expires_at=timezone.now() + timedelta(minutes=10),
        )

    def test_token_001_allows_issued_token_for_child(self):
        token = ContactDiscoveryToken(
            child=self.child,
            token_hash="b" * 64,
            expires_at=timezone.now() + timedelta(minutes=10),
        )

        token.full_clean()
        token.save()

        self.assertEqual(
            token.status,
            DiscoveryTokenStatus.ISSUED,
        )

    def test_token_002_rejects_adult_as_token_owner(self):
        token = ContactDiscoveryToken(
            child=self.adult,
            token_hash="c" * 64,
            expires_at=timezone.now() + timedelta(minutes=10),
        )

        with self.assertRaises(ValidationError) as context:
            token.full_clean()

        self.assertIn(
            "child",
            context.exception.message_dict,
        )

    def test_token_003_rejects_adult_as_used_by(self):
        token = ContactDiscoveryToken(
            child=self.child,
            token_hash="d" * 64,
            status=DiscoveryTokenStatus.USED,
            expires_at=timezone.now() + timedelta(minutes=10),
            used_by=self.adult,
            used_at=timezone.now(),
        )

        with self.assertRaises(ValidationError) as context:
            token.full_clean()

        self.assertIn(
            "used_by",
            context.exception.message_dict,
        )

    def test_token_004_database_allows_only_one_issued_token_per_child(self):
        self.create_issued_token(
            token_hash="e" * 64,
        )

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                self.create_issued_token(
                    token_hash="f" * 64,
                )

    def test_token_005_allows_new_issued_token_after_previous_is_revoked(self):
        first_token = self.create_issued_token(
            token_hash="g" * 64,
        )

        first_token.status = DiscoveryTokenStatus.REVOKED
        first_token.revoked_at = timezone.now()
        first_token.save(
            update_fields=[
                "status",
                "revoked_at",
            ]
        )

        second_token = self.create_issued_token(
            token_hash="h" * 64,
        )

        self.assertEqual(
            second_token.status,
            DiscoveryTokenStatus.ISSUED,
        )

    def test_token_006_database_rejects_used_without_usage_metadata(self):
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                ContactDiscoveryToken.objects.create(
                    child=self.child,
                    token_hash="i" * 64,
                    status=DiscoveryTokenStatus.USED,
                    expires_at=timezone.now() + timedelta(minutes=10),
                )

    def test_token_007_database_rejects_revoked_without_revoked_at(self):
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                ContactDiscoveryToken.objects.create(
                    child=self.child,
                    token_hash="j" * 64,
                    status=DiscoveryTokenStatus.REVOKED,
                    expires_at=timezone.now() + timedelta(minutes=10),
                )


class ContactRequestModelTests(TestCase):
    def setUp(self):
        self.child_one = User.objects.create_child(
            alias="request_one",
        )
        self.child_two = User.objects.create_child(
            alias="request_two",
        )
        self.child_three = User.objects.create_child(
            alias="request_three",
        )
        self.adult = User.objects.create_adult(
            email="request-adult@example.com",
            alias="request_adult",
            password="SecurePassword123!",
        )

        self.child_a, self.child_b = sorted(
            (self.child_one, self.child_two),
            key=lambda user: user.id,
        )

        self.pair = ContactPair.objects.create(
            child_a=self.child_a,
            child_b=self.child_b,
        )

    def create_alias_request(self) -> ContactRequest:
        return ContactRequest.objects.create(
            pair=self.pair,
            requester=self.child_a,
            target=self.child_b,
            discovery_method=DiscoveryMethod.ALIAS,
        )

    def create_token(self) -> ContactDiscoveryToken:
        return ContactDiscoveryToken.objects.create(
            child=self.child_b,
            token_hash="k" * 64,
            expires_at=timezone.now() + timedelta(minutes=10),
        )

    def test_request_001_allows_valid_alias_request(self):
        request = ContactRequest(
            pair=self.pair,
            requester=self.child_a,
            target=self.child_b,
            discovery_method=DiscoveryMethod.ALIAS,
        )

        request.full_clean()
        request.save()

        self.assertEqual(
            request.status,
            ContactRequestStatus.PENDING,
        )

    def test_request_002_rejects_adult_as_requester(self):
        request = ContactRequest(
            pair=self.pair,
            requester=self.adult,
            target=self.child_b,
            discovery_method=DiscoveryMethod.ALIAS,
        )

        with self.assertRaises(ValidationError) as context:
            request.full_clean()

        self.assertIn(
            "requester",
            context.exception.message_dict,
        )

    def test_request_003_rejects_adult_as_target(self):
        request = ContactRequest(
            pair=self.pair,
            requester=self.child_a,
            target=self.adult,
            discovery_method=DiscoveryMethod.ALIAS,
        )

        with self.assertRaises(ValidationError) as context:
            request.full_clean()

        self.assertIn(
            "target",
            context.exception.message_dict,
        )

    def test_request_004_rejects_pair_that_does_not_match_participants(self):
        other_a, other_b = sorted(
            (self.child_one, self.child_three),
            key=lambda user: user.id,
        )

        other_pair = ContactPair.objects.create(
            child_a=other_a,
            child_b=other_b,
        )

        request = ContactRequest(
            pair=other_pair,
            requester=self.child_a,
            target=self.child_b,
            discovery_method=DiscoveryMethod.ALIAS,
        )

        with self.assertRaises(ValidationError) as context:
            request.full_clean()

        self.assertIn(
            "pair",
            context.exception.message_dict,
        )

    def test_request_005_database_rejects_same_requester_and_target(self):
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                ContactRequest.objects.create(
                    pair=self.pair,
                    requester=self.child_a,
                    target=self.child_a,
                    discovery_method=DiscoveryMethod.ALIAS,
                )

    def test_request_006_database_allows_only_one_pending_request_per_pair(self):
        self.create_alias_request()

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                self.create_alias_request()

    def test_request_007_allows_new_pending_request_after_terminal_request(self):
        first_request = self.create_alias_request()

        first_request.status = ContactRequestStatus.CANCELLED
        first_request.resolved_by = self.child_a
        first_request.resolved_at = timezone.now()
        first_request.save(
            update_fields=[
                "status",
                "resolved_by",
                "resolved_at",
                "updated_at",
            ]
        )

        second_request = self.create_alias_request()

        self.assertEqual(
            second_request.status,
            ContactRequestStatus.PENDING,
        )

    def test_request_008_database_rejects_alias_request_with_token(self):
        token = self.create_token()

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                ContactRequest.objects.create(
                    pair=self.pair,
                    requester=self.child_a,
                    target=self.child_b,
                    discovery_method=DiscoveryMethod.ALIAS,
                    discovery_token=token,
                )

    def test_request_009_database_rejects_qr_request_without_token(self):
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                ContactRequest.objects.create(
                    pair=self.pair,
                    requester=self.child_a,
                    target=self.child_b,
                    discovery_method=DiscoveryMethod.QR,
                )

    def test_request_010_database_rejects_terminal_state_without_resolution(self):
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                ContactRequest.objects.create(
                    pair=self.pair,
                    requester=self.child_a,
                    target=self.child_b,
                    discovery_method=DiscoveryMethod.ALIAS,
                    status=ContactRequestStatus.REJECTED,
                )

    def test_request_011_discovery_token_can_back_only_one_request(self):
        token = self.create_token()

        ContactRequest.objects.create(
            pair=self.pair,
            requester=self.child_a,
            target=self.child_b,
            discovery_method=DiscoveryMethod.QR,
            discovery_token=token,
            status=ContactRequestStatus.CANCELLED,
            resolved_by=self.child_a,
            resolved_at=timezone.now(),
        )

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                ContactRequest.objects.create(
                    pair=self.pair,
                    requester=self.child_a,
                    target=self.child_b,
                    discovery_method=DiscoveryMethod.QR,
                    discovery_token=token,
                )


class ContactApprovalModelTests(TestCase):
    def setUp(self):
        self.child_one = User.objects.create_child(
            alias="approval_one",
        )
        self.child_two = User.objects.create_child(
            alias="approval_two",
        )
        self.child_three = User.objects.create_child(
            alias="approval_three",
        )
        self.adult = User.objects.create_adult(
            email="approval-adult@example.com",
            alias="approval_adult",
            password="SecurePassword123!",
        )

        self.child_a, self.child_b = sorted(
            (self.child_one, self.child_two),
            key=lambda user: user.id,
        )

        self.pair = ContactPair.objects.create(
            child_a=self.child_a,
            child_b=self.child_b,
        )

        self.contact_request = ContactRequest.objects.create(
            pair=self.pair,
            requester=self.child_a,
            target=self.child_b,
            discovery_method=DiscoveryMethod.ALIAS,
        )

    def test_approval_001_allows_pending_approval_for_request_child(self):
        approval = ContactApproval(
            contact_request=self.contact_request,
            child=self.child_a,
        )

        approval.full_clean()
        approval.save()

        self.assertEqual(
            approval.decision,
            ContactApprovalDecision.PENDING,
        )

    def test_approval_002_rejects_child_outside_request(self):
        approval = ContactApproval(
            contact_request=self.contact_request,
            child=self.child_three,
        )

        with self.assertRaises(ValidationError) as context:
            approval.full_clean()

        self.assertIn(
            "child",
            context.exception.message_dict,
        )

    def test_approval_003_rejects_adult_as_approval_child(self):
        approval = ContactApproval(
            contact_request=self.contact_request,
            child=self.adult,
        )

        with self.assertRaises(ValidationError) as context:
            approval.full_clean()

        self.assertIn(
            "child",
            context.exception.message_dict,
        )

    def test_approval_004_rejects_child_as_decision_actor(self):
        approval = ContactApproval(
            contact_request=self.contact_request,
            child=self.child_a,
            decision=ContactApprovalDecision.APPROVED,
            decided_by=self.child_b,
            decided_at=timezone.now(),
        )

        with self.assertRaises(ValidationError) as context:
            approval.full_clean()

        self.assertIn(
            "decided_by",
            context.exception.message_dict,
        )

    def test_approval_005_allows_adult_as_structural_decision_actor(self):
        approval = ContactApproval(
            contact_request=self.contact_request,
            child=self.child_a,
            decision=ContactApprovalDecision.APPROVED,
            decided_by=self.adult,
            decided_at=timezone.now(),
        )

        approval.full_clean()
        approval.save()

        self.assertEqual(
            approval.decision,
            ContactApprovalDecision.APPROVED,
        )

    def test_approval_006_database_rejects_duplicate_request_child(self):
        ContactApproval.objects.create(
            contact_request=self.contact_request,
            child=self.child_a,
        )

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                ContactApproval.objects.create(
                    contact_request=self.contact_request,
                    child=self.child_a,
                )

    def test_approval_007_database_rejects_decision_without_metadata(self):
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                ContactApproval.objects.create(
                    contact_request=self.contact_request,
                    child=self.child_a,
                    decision=ContactApprovalDecision.APPROVED,
                )

    def test_approval_008_database_rejects_pending_with_decision_metadata(self):
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                ContactApproval.objects.create(
                    contact_request=self.contact_request,
                    child=self.child_a,
                    decision=ContactApprovalDecision.PENDING,
                    decided_by=self.adult,
                    decided_at=timezone.now(),
                )


class ContactRelationshipModelTests(TestCase):
    def setUp(self):
        self.child_one = User.objects.create_child(
            alias="relationship_one",
        )
        self.child_two = User.objects.create_child(
            alias="relationship_two",
        )
        self.child_three = User.objects.create_child(
            alias="relationship_three",
        )
        self.adult = User.objects.create_adult(
            email="relationship-adult@example.com",
            alias="relationship_adult",
            password="SecurePassword123!",
        )

        self.child_a, self.child_b = sorted(
            (self.child_one, self.child_two),
            key=lambda user: user.id,
        )

        self.pair = ContactPair.objects.create(
            child_a=self.child_a,
            child_b=self.child_b,
        )

    def create_approved_request(
        self,
        *,
        pair=None,
        requester=None,
        target=None,
    ) -> ContactRequest:
        pair = pair or self.pair
        requester = requester or self.child_a
        target = target or self.child_b

        return ContactRequest.objects.create(
            pair=pair,
            requester=requester,
            target=target,
            discovery_method=DiscoveryMethod.ALIAS,
            status=ContactRequestStatus.APPROVED,
            resolved_by=self.adult,
            resolved_at=timezone.now(),
        )

    def create_active_relationship(
        self,
        *,
        source_request=None,
    ) -> ContactRelationship:
        source_request = (
            source_request
            or self.create_approved_request()
        )

        return ContactRelationship.objects.create(
            pair=source_request.pair,
            source_request=source_request,
        )

    def test_relationship_001_allows_approved_source_request(self):
        request = self.create_approved_request()

        relationship = ContactRelationship(
            pair=self.pair,
            source_request=request,
        )

        relationship.full_clean()
        relationship.save()

        self.assertEqual(
            relationship.status,
            ContactRelationshipStatus.ACTIVE,
        )

    def test_relationship_002_rejects_non_approved_source_request(self):
        request = ContactRequest.objects.create(
            pair=self.pair,
            requester=self.child_a,
            target=self.child_b,
            discovery_method=DiscoveryMethod.ALIAS,
        )

        relationship = ContactRelationship(
            pair=self.pair,
            source_request=request,
        )

        with self.assertRaises(ValidationError) as context:
            relationship.full_clean()

        self.assertIn(
            "source_request",
            context.exception.message_dict,
        )

    def test_relationship_003_rejects_source_request_from_other_pair(self):
        other_a, other_b = sorted(
            (self.child_one, self.child_three),
            key=lambda user: user.id,
        )

        other_pair = ContactPair.objects.create(
            child_a=other_a,
            child_b=other_b,
        )

        request = self.create_approved_request(
            pair=other_pair,
            requester=other_a,
            target=other_b,
        )

        relationship = ContactRelationship(
            pair=self.pair,
            source_request=request,
        )

        with self.assertRaises(ValidationError) as context:
            relationship.full_clean()

        self.assertIn(
            "source_request",
            context.exception.message_dict,
        )

    def test_relationship_004_database_allows_only_one_active_per_pair(self):
        self.create_active_relationship()

        second_request = self.create_approved_request()

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                ContactRelationship.objects.create(
                    pair=self.pair,
                    source_request=second_request,
                )

    def test_relationship_005_allows_new_active_after_revocation(self):
        first = self.create_active_relationship()

        first.status = ContactRelationshipStatus.REVOKED
        first.revoked_by = self.adult
        first.revoked_at = timezone.now()
        first.save(
            update_fields=[
                "status",
                "revoked_by",
                "revoked_at",
                "updated_at",
            ]
        )

        second_request = self.create_approved_request()

        second = ContactRelationship.objects.create(
            pair=self.pair,
            source_request=second_request,
        )

        self.assertEqual(
            second.status,
            ContactRelationshipStatus.ACTIVE,
        )

    def test_relationship_006_database_rejects_revoked_without_metadata(self):
        request = self.create_approved_request()

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                ContactRelationship.objects.create(
                    pair=self.pair,
                    source_request=request,
                    status=ContactRelationshipStatus.REVOKED,
                )

    def test_relationship_007_rejects_child_as_revocation_actor(self):
        request = self.create_approved_request()

        relationship = ContactRelationship(
            pair=self.pair,
            source_request=request,
            status=ContactRelationshipStatus.REVOKED,
            revoked_by=self.child_a,
            revoked_at=timezone.now(),
        )

        with self.assertRaises(ValidationError) as context:
            relationship.full_clean()

        self.assertIn(
            "revoked_by",
            context.exception.message_dict,
        )

    def test_relationship_008_source_request_can_back_only_one_relationship(self):
        request = self.create_approved_request()

        first = ContactRelationship.objects.create(
            pair=self.pair,
            source_request=request,
        )

        first.status = ContactRelationshipStatus.REVOKED
        first.revoked_by = self.adult
        first.revoked_at = timezone.now()
        first.save(
            update_fields=[
                "status",
                "revoked_by",
                "revoked_at",
                "updated_at",
            ]
        )

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                ContactRelationship.objects.create(
                    pair=self.pair,
                    source_request=request,
                )


class ContactBlockModelTests(TestCase):
    def setUp(self):
        self.child_one = User.objects.create_child(
            alias="block_one",
        )
        self.child_two = User.objects.create_child(
            alias="block_two",
        )
        self.child_three = User.objects.create_child(
            alias="block_three",
        )
        self.adult = User.objects.create_adult(
            email="block-adult@example.com",
            alias="block_adult",
            password="SecurePassword123!",
        )

        self.child_a, self.child_b = sorted(
            (self.child_one, self.child_two),
            key=lambda user: user.id,
        )

        self.pair = ContactPair.objects.create(
            child_a=self.child_a,
            child_b=self.child_b,
        )

        self.request = ContactRequest.objects.create(
            pair=self.pair,
            requester=self.child_a,
            target=self.child_b,
            discovery_method=DiscoveryMethod.ALIAS,
            status=ContactRequestStatus.APPROVED,
            resolved_by=self.adult,
            resolved_at=timezone.now(),
        )

        self.relationship = ContactRelationship.objects.create(
            pair=self.pair,
            source_request=self.request,
        )

    def test_block_001_allows_active_child_to_child_block(self):
        block = ContactBlock(
            pair=self.pair,
            origin_relationship=self.relationship,
            blocker=self.child_a,
            blocked=self.child_b,
            reason=ContactBlockReason.UNCOMFORTABLE,
        )

        block.full_clean()
        block.save()

        self.assertEqual(
            block.status,
            ContactBlockStatus.ACTIVE,
        )

    def test_block_002_rejects_adult_as_blocker(self):
        block = ContactBlock(
            pair=self.pair,
            origin_relationship=self.relationship,
            blocker=self.adult,
            blocked=self.child_b,
        )

        with self.assertRaises(ValidationError) as context:
            block.full_clean()

        self.assertIn(
            "blocker",
            context.exception.message_dict,
        )

    def test_block_003_rejects_adult_as_blocked(self):
        block = ContactBlock(
            pair=self.pair,
            origin_relationship=self.relationship,
            blocker=self.child_a,
            blocked=self.adult,
        )

        with self.assertRaises(ValidationError) as context:
            block.full_clean()

        self.assertIn(
            "blocked",
            context.exception.message_dict,
        )

    def test_block_004_database_rejects_same_child_on_both_sides(self):
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                ContactBlock.objects.create(
                    pair=self.pair,
                    origin_relationship=self.relationship,
                    blocker=self.child_a,
                    blocked=self.child_a,
                )

    def test_block_005_rejects_pair_that_does_not_match_children(self):
        other_a, other_b = sorted(
            (self.child_one, self.child_three),
            key=lambda user: user.id,
        )

        other_pair = ContactPair.objects.create(
            child_a=other_a,
            child_b=other_b,
        )

        block = ContactBlock(
            pair=other_pair,
            origin_relationship=self.relationship,
            blocker=self.child_a,
            blocked=self.child_b,
        )

        with self.assertRaises(ValidationError) as context:
            block.full_clean()

        self.assertIn(
            "pair",
            context.exception.message_dict,
        )

    def test_block_006_rejects_relationship_from_other_pair(self):
        other_a, other_b = sorted(
            (self.child_one, self.child_three),
            key=lambda user: user.id,
        )

        other_pair = ContactPair.objects.create(
            child_a=other_a,
            child_b=other_b,
        )

        other_request = ContactRequest.objects.create(
            pair=other_pair,
            requester=other_a,
            target=other_b,
            discovery_method=DiscoveryMethod.ALIAS,
            status=ContactRequestStatus.APPROVED,
            resolved_by=self.adult,
            resolved_at=timezone.now(),
        )

        other_relationship = ContactRelationship.objects.create(
            pair=other_pair,
            source_request=other_request,
        )

        block = ContactBlock(
            pair=self.pair,
            origin_relationship=other_relationship,
            blocker=self.child_a,
            blocked=self.child_b,
        )

        with self.assertRaises(ValidationError) as context:
            block.full_clean()

        self.assertIn(
            "origin_relationship",
            context.exception.message_dict,
        )

    def test_block_007_database_allows_only_one_active_same_direction(self):
        ContactBlock.objects.create(
            pair=self.pair,
            origin_relationship=self.relationship,
            blocker=self.child_a,
            blocked=self.child_b,
        )

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                ContactBlock.objects.create(
                    pair=self.pair,
                    origin_relationship=self.relationship,
                    blocker=self.child_a,
                    blocked=self.child_b,
                )

    def test_block_008_allows_reciprocal_active_blocks(self):
        first = ContactBlock.objects.create(
            pair=self.pair,
            origin_relationship=self.relationship,
            blocker=self.child_a,
            blocked=self.child_b,
        )

        second = ContactBlock.objects.create(
            pair=self.pair,
            origin_relationship=self.relationship,
            blocker=self.child_b,
            blocked=self.child_a,
        )

        self.assertEqual(
            ContactBlock.objects.filter(
                pair=self.pair,
                status=ContactBlockStatus.ACTIVE,
            ).count(),
            2,
        )
        self.assertNotEqual(first.pk, second.pk)

    def test_block_009_allows_new_same_direction_after_resolution(self):
        first = ContactBlock.objects.create(
            pair=self.pair,
            origin_relationship=self.relationship,
            blocker=self.child_a,
            blocked=self.child_b,
        )

        first.status = ContactBlockStatus.RESOLVED
        first.resolved_by = self.adult
        first.resolved_at = timezone.now()
        first.save(
            update_fields=[
                "status",
                "resolved_by",
                "resolved_at",
                "updated_at",
            ]
        )

        second = ContactBlock.objects.create(
            pair=self.pair,
            origin_relationship=self.relationship,
            blocker=self.child_a,
            blocked=self.child_b,
        )

        self.assertEqual(
            second.status,
            ContactBlockStatus.ACTIVE,
        )

    def test_block_010_database_rejects_resolved_without_metadata(self):
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                ContactBlock.objects.create(
                    pair=self.pair,
                    origin_relationship=self.relationship,
                    blocker=self.child_a,
                    blocked=self.child_b,
                    status=ContactBlockStatus.RESOLVED,
                )

    def test_block_011_rejects_child_as_resolution_actor(self):
        block = ContactBlock(
            pair=self.pair,
            origin_relationship=self.relationship,
            blocker=self.child_a,
            blocked=self.child_b,
            status=ContactBlockStatus.RESOLVED,
            resolved_by=self.child_a,
            resolved_at=timezone.now(),
        )

        with self.assertRaises(ValidationError) as context:
            block.full_clean()

        self.assertIn(
            "resolved_by",
            context.exception.message_dict,
        )

    def test_block_012_active_block_survives_relationship_revocation(self):
        block = ContactBlock.objects.create(
            pair=self.pair,
            origin_relationship=self.relationship,
            blocker=self.child_a,
            blocked=self.child_b,
        )

        self.relationship.status = ContactRelationshipStatus.REVOKED
        self.relationship.revoked_by = self.adult
        self.relationship.revoked_at = timezone.now()
        self.relationship.save(
            update_fields=[
                "status",
                "revoked_by",
                "revoked_at",
                "updated_at",
            ]
        )

        block.refresh_from_db()

        self.assertEqual(
            block.status,
            ContactBlockStatus.ACTIVE,
        )
        self.assertEqual(
            block.origin_relationship.status,
            ContactRelationshipStatus.REVOKED,
        )
