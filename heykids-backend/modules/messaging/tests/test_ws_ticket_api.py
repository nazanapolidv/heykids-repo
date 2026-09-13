from unittest.mock import patch

from django.test import TestCase
from django.urls import reverse

from rest_framework.exceptions import Throttled
from rest_framework.test import APIClient

from rest_framework_simplejwt.tokens import (
    AccessToken,
)

from modules.accounts.models import User
from modules.messaging.ws_auth import (
    IssuedWSTicket,
    WSTicketUnavailableError,
)


class WSTicketAPITests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.child = User.objects.create_child(
            alias="m4.ws.api.child"
        )

        cls.adult = User.objects.create_adult(
            email="m4.ws.api.adult@example.com",
            alias="m4.ws.api.adult",
            password="SecurePassword123!",
        )

    def setUp(self):
        self.client = APIClient()

        self.url = reverse(
            "messaging:ws-ticket"
        )

        throttle_patcher = patch(
            "modules.messaging.api.throttling._consume"
        )
        self.consume_rate_limit = (
            throttle_patcher.start()
        )
        self.addCleanup(
            throttle_patcher.stop
        )

        issue_patcher = patch(
            "modules.messaging.api.views."
            "issue_ws_ticket"
        )
        self.issue_ticket = (
            issue_patcher.start()
        )
        self.addCleanup(
            issue_patcher.stop
        )

        self.issue_ticket.return_value = (
            IssuedWSTicket(
                ticket="opaque-ticket-value",
                expires_in=60,
            )
        )

    def _authenticate(
        self,
        user,
    ):
        access = AccessToken.for_user(
            user
        )

        self.client.credentials(
            HTTP_AUTHORIZATION=(
                f"Bearer {access}"
            )
        )

        return access

    def _assert_no_cache(
        self,
        response,
    ):
        self.assertEqual(
            response["Cache-Control"],
            "no-store, no-cache, max-age=0",
        )
        self.assertEqual(
            response["Pragma"],
            "no-cache",
        )

    def _assert_error(
        self,
        response,
        *,
        status_code,
        code,
    ):
        self.assertEqual(
            response.status_code,
            status_code,
        )
        self.assertEqual(
            response.data["error"]["code"],
            code,
        )

    def test_ws_ticket_api_001_child_receives_ticket(
        self,
    ):
        access = self._authenticate(
            self.child
        )

        response = self.client.post(
            self.url,
            {},
            format="json",
        )

        self.assertEqual(
            response.status_code,
            200,
        )
        self.assertEqual(
            response.data,
            {
                "ticket": (
                    "opaque-ticket-value"
                ),
                "expires_in": 60,
            },
        )

        self.issue_ticket.assert_called_once_with(
            user_id=self.child.pk,
            access_expires_at=int(
                access["exp"]
            ),
        )

        self._assert_no_cache(
            response
        )

    def test_ws_ticket_api_002_requires_authentication(
        self,
    ):
        response = self.client.post(
            self.url,
            {},
            format="json",
        )

        self._assert_error(
            response,
            status_code=401,
            code="authentication_failed",
        )

        self.issue_ticket.assert_not_called()

    def test_ws_ticket_api_003_adult_is_forbidden(
        self,
    ):
        self._authenticate(
            self.adult
        )

        response = self.client.post(
            self.url,
            {},
            format="json",
        )

        self._assert_error(
            response,
            status_code=403,
            code="role_not_allowed",
        )

        self.issue_ticket.assert_not_called()

    def test_ws_ticket_api_004_rejects_unknown_payload(
        self,
    ):
        self._authenticate(
            self.child
        )

        response = self.client.post(
            self.url,
            {
                "unexpected": "value",
            },
            format="json",
        )

        self._assert_error(
            response,
            status_code=400,
            code="invalid_request",
        )

        self.issue_ticket.assert_not_called()

    def test_ws_ticket_api_005_uses_ticket_and_global_quota(
        self,
    ):
        self._authenticate(
            self.child
        )

        response = self.client.post(
            self.url,
            {},
            format="json",
        )

        self.assertEqual(
            response.status_code,
            200,
        )

        quota_sets = (
            self.consume_rate_limit
            .call_args.kwargs[
                "quota_sets"
            ]
        )

        self.assertEqual(
            [item[0] for item in quota_sets],
            [
                "ws_ticket_issue",
                "global",
            ],
        )

    def test_ws_ticket_api_006_rate_limit_returns_429(
        self,
    ):
        self._authenticate(
            self.child
        )

        self.consume_rate_limit.side_effect = (
            Throttled(wait=7)
        )

        response = self.client.post(
            self.url,
            {},
            format="json",
        )

        self._assert_error(
            response,
            status_code=429,
            code="rate_limited",
        )

        self.assertEqual(
            response["Retry-After"],
            "7",
        )

        self.issue_ticket.assert_not_called()

    def test_ws_ticket_api_007_ticket_redis_failure_returns_503(
        self,
    ):
        self._authenticate(
            self.child
        )

        self.issue_ticket.side_effect = (
            WSTicketUnavailableError(
                "Redis no disponible"
            )
        )

        response = self.client.post(
            self.url,
            {},
            format="json",
        )

        self._assert_error(
            response,
            status_code=503,
            code="service_unavailable",
        )

        self.assertNotIn(
            "Redis no disponible",
            str(response.data),
        )

    def test_ws_ticket_api_008_response_has_no_internal_data(
        self,
    ):
        self._authenticate(
            self.child
        )

        response = self.client.post(
            self.url,
            {},
            format="json",
        )

        self.assertEqual(
            set(response.data),
            {
                "ticket",
                "expires_in",
            },
        )

        serialized = str(
            response.data
        ).lower()

        for forbidden in (
            "user_id",
            "access_expires_at",
            "issued_at",
            "hash",
            "redis",
            "jwt",
        ):
            with self.subTest(
                forbidden=forbidden
            ):
                self.assertNotIn(
                    forbidden,
                    serialized,
                )

    def test_ws_ticket_api_009_inactive_child_is_rejected(
        self,
    ):
        access = AccessToken.for_user(
            self.child
        )

        self.child.is_active = False
        self.child.save(
            update_fields=[
                "is_active",
                "updated_at",
            ]
        )

        self.client.credentials(
            HTTP_AUTHORIZATION=(
                f"Bearer {access}"
            )
        )

        response = self.client.post(
            self.url,
            {},
            format="json",
        )

        self.assertIn(
            response.status_code,
            (401, 403),
        )

        self.issue_ticket.assert_not_called()
