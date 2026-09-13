from unittest.mock import patch
from uuid import uuid4

from django.conf import settings
from django.test import TestCase
from django.urls import reverse

from redis import Redis

from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import AccessToken

from modules.accounts.models import User
from modules.messaging import ws_auth


class WSTicketAPIRedisIntegrationTests(
    TestCase
):
    @classmethod
    def setUpTestData(cls):
        cls.child = User.objects.create_child(
            alias="m4.ws.api.redis.child"
        )

    def setUp(self):
        self.client = APIClient()

        self.url = reverse(
            "messaging:ws-ticket"
        )

        access = AccessToken.for_user(
            self.child
        )

        self.client.credentials(
            HTTP_AUTHORIZATION=(
                f"Bearer {access}"
            )
        )

        throttle_patcher = patch(
            "modules.messaging.api.throttling._consume"
        )
        throttle_patcher.start()
        self.addCleanup(
            throttle_patcher.stop
        )

        self.prefix = (
            "heykids:messaging:ws-ticket:"
            f"api-test:{uuid4().hex}"
        )

        prefix_patcher = patch.object(
            ws_auth,
            "WS_TICKET_KEY_PREFIX",
            self.prefix,
        )
        prefix_patcher.start()
        self.addCleanup(
            prefix_patcher.stop
        )

        self.redis = Redis.from_url(
            settings.MESSAGING_WS_REDIS_URL,
            socket_connect_timeout=1,
            socket_timeout=1,
            decode_responses=True,
        )

        self.assertTrue(
            self.redis.ping()
        )

        self.addCleanup(
            self.redis.close
        )
        self.addCleanup(
            self._cleanup_test_keys
        )

    def _cleanup_test_keys(self):
        keys = list(
            self.redis.scan_iter(
                match=f"{self.prefix}:*"
            )
        )

        if keys:
            self.redis.delete(*keys)

    def test_ws_ticket_api_redis_001_issue_and_consume_real_ticket(
        self,
    ):
        response = self.client.post(
            self.url,
            {},
            format="json",
        )

        self.assertEqual(
            response.status_code,
            200,
        )

        raw_ticket = response.data[
            "ticket"
        ]

        key = ws_auth._ticket_key(
            raw_ticket
        )

        self.assertTrue(
            self.redis.exists(key)
        )
        self.assertNotIn(
            raw_ticket,
            key,
        )

        consumed = (
            ws_auth.consume_ws_ticket(
                raw_ticket=raw_ticket
            )
        )

        self.assertIsNotNone(
            consumed
        )
        self.assertEqual(
            consumed.user.pk,
            self.child.pk,
        )

        self.assertIsNone(
            ws_auth.consume_ws_ticket(
                raw_ticket=raw_ticket
            )
        )
