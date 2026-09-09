from unittest.mock import patch

from django.test import TestCase
from django.urls import reverse

from rest_framework import status
from rest_framework.exceptions import Throttled
from rest_framework.test import APIClient

from rest_framework_simplejwt.tokens import AccessToken

from modules.accounts.models import User
from modules.contacts.api.throttling import ContactRateLimitUnavailable
from modules.contacts.exceptions import DiscoveryTokenInvalidError
from modules.contacts.models import (
    ContactDiscoveryToken,
    DiscoveryTokenStatus,
)
from modules.contacts.services import resolve_discovery_token
from modules.families.models import (
    Family,
    FamilyMembership,
    GuardianRelationship,
    GuardianRole,
)


class DiscoveryQRAPITests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.primary = User.objects.create_adult(
            email="api-qr-primary@example.com",
            alias="api.qr.primary",
            password="SecurePassword123!",
        )
        cls.child = User.objects.create_child(
            alias="api.qr.child",
        )

        cls.family = Family.objects.create(
            name="API QR Family",
            created_by=cls.primary,
        )

        FamilyMembership.objects.create(
            family=cls.family,
            user=cls.primary,
        )
        FamilyMembership.objects.create(
            family=cls.family,
            user=cls.child,
        )
        GuardianRelationship.objects.create(
            family=cls.family,
            guardian=cls.primary,
            child=cls.child,
            role=GuardianRole.PRIMARY,
            created_by=cls.primary,
        )

    def setUp(self):
        self.client = APIClient()
        self.url = reverse("contacts:discovery-qr")

        # El rate limiter se prueba por separado contra Redis real.
        patcher = patch(
            "modules.contacts.api.throttling.consume_contact_quota"
        )
        self.consume_quota = patcher.start()
        self.addCleanup(patcher.stop)

    def _authenticate(self, user):
        access = AccessToken.for_user(user)
        self.client.credentials(
            HTTP_AUTHORIZATION=f"Bearer {access}"
        )

    def _post(self, data=None, **kwargs):
        return self.client.post(
            self.url,
            {} if data is None else data,
            format="json",
            **kwargs,
        )

    def test_qr_api_001_child_generates_minimal_response(self):
        self._authenticate(self.child)

        response = self._post()

        self.assertEqual(response.status_code, 201)
        self.assertEqual(
            set(response.data),
            {"raw_token", "expires_at"},
        )
        self.assertIsInstance(response.data["raw_token"], str)
        self.assertTrue(response.data["raw_token"])
        self.assertIsNotNone(response.data["expires_at"])

        self.assertEqual(
            response["Cache-Control"],
            "no-store, no-cache, max-age=0",
        )
        self.assertEqual(response["Pragma"], "no-cache")

        token = ContactDiscoveryToken.objects.get(
            child=self.child,
        )
        self.assertEqual(token.status, DiscoveryTokenStatus.ISSUED)

        resolved = resolve_discovery_token(
            raw_token=response.data["raw_token"],
        )
        self.assertEqual(resolved.pk, self.child.pk)

    def test_qr_api_002_anonymous_request_is_rejected(self):
        response = self._post()

        self.assertEqual(
            response.status_code,
            status.HTTP_401_UNAUTHORIZED,
        )
        self.assertFalse(ContactDiscoveryToken.objects.exists())
        self.consume_quota.assert_not_called()

    def test_qr_api_003_adult_cannot_generate_child_qr(self):
        self._authenticate(self.primary)

        response = self._post()

        self.assertEqual(
            response.status_code,
            status.HTTP_403_FORBIDDEN,
        )
        self.assertFalse(ContactDiscoveryToken.objects.exists())
        self.consume_quota.assert_not_called()

    def test_qr_api_004_inactive_child_is_rejected_by_jwt(self):
        self._authenticate(self.child)

        User.objects.filter(pk=self.child.pk).update(
            is_active=False,
        )

        response = self._post()

        # JWTAuthentication consulta el estado actual del usuario.
        self.assertEqual(
            response.status_code,
            status.HTTP_401_UNAUTHORIZED,
        )
        self.assertFalse(ContactDiscoveryToken.objects.exists())

    def test_qr_api_005_rejects_unexpected_payload(self):
        self._authenticate(self.child)

        response = self._post({
            "child_id": str(self.child.pk),
            "status": "ISSUED",
        })

        self.assertEqual(response.status_code, 400)
        self.assertIn("non_field_errors", response.data)
        self.assertFalse(ContactDiscoveryToken.objects.exists())

    def test_qr_api_006_regeneration_revokes_previous_token(self):
        self._authenticate(self.child)

        first = self._post()
        self.assertEqual(first.status_code, 201)
        first_raw = first.data["raw_token"]

        first_token = ContactDiscoveryToken.objects.get(
            child=self.child,
            status=DiscoveryTokenStatus.ISSUED,
        )

        second = self._post()
        self.assertEqual(second.status_code, 201)
        second_raw = second.data["raw_token"]

        self.assertNotEqual(first_raw, second_raw)

        first_token.refresh_from_db()
        self.assertEqual(
            first_token.status,
            DiscoveryTokenStatus.REVOKED,
        )

        self.assertEqual(
            ContactDiscoveryToken.objects.filter(
                child=self.child,
                status=DiscoveryTokenStatus.ISSUED,
            ).count(),
            1,
        )

        with self.assertRaises(DiscoveryTokenInvalidError):
            resolve_discovery_token(raw_token=first_raw)

        resolved = resolve_discovery_token(
            raw_token=second_raw,
        )
        self.assertEqual(resolved.pk, self.child.pk)

    def test_qr_api_007_uses_expected_scope_and_remote_addr(self):
        self._authenticate(self.child)

        response = self._post(
            REMOTE_ADDR="2001:db8::10",
            HTTP_X_FORWARDED_FOR="203.0.113.7",
        )

        self.assertEqual(response.status_code, 201)
        self.consume_quota.assert_called_once_with(
            scope="discovery_issue",
            user_id=self.child.pk,
            origin="2001:db8::10",
        )

    def test_qr_api_008_throttling_prevents_token_creation(self):
        self._authenticate(self.child)
        self.consume_quota.side_effect = Throttled(wait=3)

        with patch(
            "modules.contacts.api.views.generate_discovery_token"
        ) as generate:
            response = self._post()

        self.assertEqual(response.status_code, 429)
        generate.assert_not_called()
        self.assertFalse(ContactDiscoveryToken.objects.exists())
        self.assertNotIn("raw_token", response.data)

    def test_qr_api_009_redis_failure_prevents_token_creation(self):
        self._authenticate(self.child)
        self.consume_quota.side_effect = ContactRateLimitUnavailable()

        with patch(
            "modules.contacts.api.views.generate_discovery_token"
        ) as generate:
            response = self._post()

        self.assertEqual(response.status_code, 503)
        generate.assert_not_called()
        self.assertFalse(ContactDiscoveryToken.objects.exists())
        self.assertNotIn("raw_token", response.data)
