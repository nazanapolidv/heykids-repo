import hashlib
from datetime import timedelta
from unittest.mock import patch

from django.test import TestCase
from django.utils import timezone

from modules.accounts.models import User
from modules.contacts.exceptions import (
    ContactPairEligibilityError,
    DiscoveryTokenEligibilityError,
    DiscoveryTokenGenerationError,
)
from modules.contacts.models import (
    ContactDiscoveryToken,
    ContactPair,
    DiscoveryTokenStatus,
)
from modules.contacts.services import (
    DISCOVERY_TOKEN_TTL,
    generate_discovery_token,
    get_or_create_contact_pair,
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
