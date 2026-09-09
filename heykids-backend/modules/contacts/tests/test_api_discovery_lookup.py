from datetime import timedelta
from unittest.mock import patch

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from rest_framework.exceptions import Throttled
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import AccessToken

from modules.accounts.models import User
from modules.contacts.api.throttling import ContactRateLimitUnavailable
from modules.contacts.models import (
    ContactBlockReason,
    ContactDiscoveryToken,
    DiscoveryTokenStatus,
)
from modules.contacts.services import (
    block_contact,
    generate_discovery_token,
)
from modules.contacts.tests.test_services import BlockContactTests
from modules.families.models import FamilyStatus


class DiscoveryLookupAPITests(TestCase):
    @classmethod
    def setUpTestData(cls):
        BlockContactTests.setUpTestData.__func__(cls)

    def setUp(self):
        self.client = APIClient()
        self.alias_url = reverse("contacts:discovery-alias")
        self.qr_url = reverse("contacts:discovery-qr-resolve")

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

    def _post(self, url, data, **kwargs):
        return self.client.post(
            url,
            data,
            format="json",
            **kwargs,
        )

    def _issue_qr(self, child):
        return generate_discovery_token(child=child)

    def _assert_private(self, response):
        self.assertEqual(
            response["Cache-Control"],
            "no-store, no-cache, max-age=0",
        )
        self.assertEqual(response["Pragma"], "no-cache")

    def test_lookup_001_alias_exact_returns_only_alias(self):
        self._authenticate(self.child_a)

        response = self._post(
            self.alias_url,
            {"alias": f"  {self.child_b.alias.upper()}  "},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.data,
            {"alias": self.child_b.alias},
        )
        self._assert_private(response)

    def test_lookup_002_alias_unavailable_is_neutral(self):
        self._authenticate(self.child_a)

        cases = (
            "alias.inexistente",
            self.primary_b.alias,
            self.outsider.alias,
            self.child_a.alias,
            self.child_b.alias[:5],
        )

        responses = [
            self._post(self.alias_url, {"alias": alias})
            for alias in cases
        ]

        for response in responses:
            with self.subTest(response=response.data):
                self.assertEqual(response.status_code, 404)
                self._assert_private(response)

        self.assertTrue(
            all(
                response.data == responses[0].data
                for response in responses
            )
        )

    def test_lookup_003_qr_is_read_only_and_minimal(self):
        self._authenticate(self.child_a)
        token, raw_token = self._issue_qr(self.child_b)

        for _ in range(2):
            response = self._post(
                self.qr_url,
                {"raw_token": raw_token},
            )

            self.assertEqual(response.status_code, 200)
            self.assertEqual(
                response.data,
                {"alias": self.child_b.alias},
            )
            self._assert_private(response)

        token.refresh_from_db()
        self.assertEqual(
            token.status,
            DiscoveryTokenStatus.ISSUED,
        )
        self.assertIsNone(token.used_by_id)
        self.assertIsNone(token.used_at)

    def test_lookup_004_invalid_expired_and_self_qr_are_neutral(self):
        self._authenticate(self.child_a)

        invalid = self._post(
            self.qr_url,
            {"raw_token": "qr-inexistente"},
        )
        self.assertEqual(invalid.status_code, 400)

        token, raw_token = self._issue_qr(self.child_a)

        own = self._post(
            self.qr_url,
            {"raw_token": raw_token},
        )
        self.assertEqual(own.status_code, 400)

        ContactDiscoveryToken.objects.filter(
            pk=token.pk,
        ).update(
            expires_at=timezone.now() - timedelta(seconds=1),
        )

        expired = self._post(
            self.qr_url,
            {"raw_token": raw_token},
        )
        self.assertEqual(expired.status_code, 400)

        self.assertEqual(invalid.data, own.data)
        self.assertEqual(invalid.data, expired.data)

        for response in (invalid, own, expired):
            self._assert_private(response)

    def test_lookup_005_block_hides_both_directions(self):
        _, raw_a = self._issue_qr(self.child_a)
        _, raw_b = self._issue_qr(self.child_b)

        block_contact(
            blocker=self.child_a,
            relationship_id=self.relationship.pk,
            reason=ContactBlockReason.UNCOMFORTABLE,
        )

        for requester, target, raw_token in (
            (self.child_a, self.child_b, raw_b),
            (self.child_b, self.child_a, raw_a),
        ):
            with self.subTest(requester=requester.pk):
                self._authenticate(requester)

                alias_response = self._post(
                    self.alias_url,
                    {"alias": target.alias},
                )
                qr_response = self._post(
                    self.qr_url,
                    {"raw_token": raw_token},
                )

                self.assertEqual(alias_response.status_code, 404)
                self.assertEqual(qr_response.status_code, 400)
                self._assert_private(alias_response)
                self._assert_private(qr_response)

        self.assertEqual(
            ContactDiscoveryToken.objects.filter(
                status=DiscoveryTokenStatus.ISSUED,
            ).count(),
            2,
        )

    def test_lookup_006_inactive_target_is_unavailable(self):
        self._authenticate(self.child_a)
        _, raw_token = self._issue_qr(self.child_b)

        User.objects.filter(pk=self.child_b.pk).update(
            is_active=False,
        )

        alias_response = self._post(
            self.alias_url,
            {"alias": self.child_b.alias},
        )
        qr_response = self._post(
            self.qr_url,
            {"raw_token": raw_token},
        )

        self.assertEqual(alias_response.status_code, 404)
        self.assertEqual(qr_response.status_code, 400)

    def test_lookup_007_requester_requires_valid_supervision(self):
        self._authenticate(self.child_a)
        _, raw_token = self._issue_qr(self.child_b)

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

        for url, data in (
            (self.alias_url, {"alias": self.child_b.alias}),
            (self.qr_url, {"raw_token": raw_token}),
        ):
            with self.subTest(url=url):
                response = self._post(url, data)
                self.assertEqual(response.status_code, 403)
                self._assert_private(response)

    def test_lookup_008_authentication_and_roles(self):
        _, raw_token = self._issue_qr(self.child_b)

        endpoints = (
            (self.alias_url, {"alias": self.child_b.alias}),
            (self.qr_url, {"raw_token": raw_token}),
        )

        for url, data in endpoints:
            with self.subTest(url=url):
                self.client.credentials()
                anonymous = self._post(url, data)
                self.assertEqual(anonymous.status_code, 401)

                self._authenticate(self.primary_a)
                adult = self._post(url, data)
                self.assertEqual(adult.status_code, 403)

                self._authenticate(self.child_a)
                User.objects.filter(pk=self.child_a.pk).update(
                    is_active=False,
                )
                inactive = self._post(url, data)
                self.assertEqual(inactive.status_code, 401)

                self._assert_private(anonymous)
                self._assert_private(adult)
                self._assert_private(inactive)

    def test_lookup_009_rejects_unexpected_payload(self):
        self._authenticate(self.child_a)

        cases = (
            (
                self.alias_url,
                {"alias": self.child_b.alias, "child_id": "internal"},
                "discover_contact_by_alias",
            ),
            (
                self.qr_url,
                {"raw_token": "abc", "token_hash": "internal"},
                "discover_contact_by_token",
            ),
        )

        for url, data, service_name in cases:
            with self.subTest(url=url):
                with patch(
                    f"modules.contacts.api.views.{service_name}"
                ) as service:
                    response = self._post(url, data)

                self.assertEqual(response.status_code, 400)
                self.assertIn("non_field_errors", response.data)
                service.assert_not_called()

    def test_lookup_010_uses_expected_scopes_and_remote_addr(self):
        self._authenticate(self.child_a)
        _, raw_token = self._issue_qr(self.child_b)

        cases = (
            (
                self.alias_url,
                {"alias": self.child_b.alias},
                "discovery_alias",
            ),
            (
                self.qr_url,
                {"raw_token": raw_token},
                "discovery_qr",
            ),
        )

        for url, data, scope in cases:
            with self.subTest(scope=scope):
                self.consume_quota.reset_mock()

                response = self._post(
                    url,
                    data,
                    REMOTE_ADDR="2001:db8::10",
                    HTTP_X_FORWARDED_FOR="203.0.113.7",
                )

                self.assertEqual(response.status_code, 200)
                self.consume_quota.assert_called_once_with(
                    scope=scope,
                    user_id=self.child_a.pk,
                    origin="2001:db8::10",
                )

    def test_lookup_011_throttling_prevents_discovery(self):
        self._authenticate(self.child_a)
        self.consume_quota.side_effect = Throttled(wait=3)

        for url, data, service_name in (
            (
                self.alias_url,
                {"alias": self.child_b.alias},
                "discover_contact_by_alias",
            ),
            (
                self.qr_url,
                {"raw_token": "abc"},
                "discover_contact_by_token",
            ),
        ):
            with self.subTest(url=url):
                with patch(
                    f"modules.contacts.api.views.{service_name}"
                ) as service:
                    response = self._post(url, data)

                self.assertEqual(response.status_code, 429)
                service.assert_not_called()
                self._assert_private(response)

    def test_lookup_012_redis_failure_prevents_discovery(self):
        self._authenticate(self.child_a)
        self.consume_quota.side_effect = ContactRateLimitUnavailable()

        for url, data, service_name in (
            (
                self.alias_url,
                {"alias": self.child_b.alias},
                "discover_contact_by_alias",
            ),
            (
                self.qr_url,
                {"raw_token": "abc"},
                "discover_contact_by_token",
            ),
        ):
            with self.subTest(url=url):
                with patch(
                    f"modules.contacts.api.views.{service_name}"
                ) as service:
                    response = self._post(url, data)

                self.assertEqual(response.status_code, 503)
                service.assert_not_called()
                self._assert_private(response)
