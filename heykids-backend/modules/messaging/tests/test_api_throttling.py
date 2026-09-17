from types import SimpleNamespace
from unittest.mock import Mock, patch
from uuid import uuid4

from django.core.exceptions import ImproperlyConfigured
from django.test import SimpleTestCase

from redis.exceptions import ConnectionError as RedisConnectionError

from rest_framework.exceptions import Throttled

from modules.accounts.models import User, UserType
from modules.messaging.api import throttling
from modules.messaging.api.throttling import (
    MessagingRateLimitUnavailable,
    MessagingRateThrottle,
    consume_messaging_global_quota,
    consume_messaging_operation_quota,
)


class MessagingRateThrottleTests(SimpleTestCase):
    def setUp(self):
        self.user_id = uuid4()

    def test_rl_001_policies_match_m4_contract(self):
        self.assertEqual(
            throttling.RATE_POLICIES,
            {
                "conversation_resolve": (
                    (20, 60000),
                    (80, 60000),
                ),
                "read": (
                    (120, 60000),
                    (360, 60000),
                ),
                "message_create": (
                    (30, 60000),
                    (120, 60000),
                ),
                "ws_ticket_issue": (
                    (10, 60000),
                    (60, 60000),
                ),
            },
        )

        self.assertEqual(
            throttling.GLOBAL_USER_POLICY,
            (180, 60000),
        )
        self.assertEqual(
            throttling.GLOBAL_ORIGIN_POLICY,
            (600, 60000),
        )

    @patch(
        "modules.messaging.api.throttling."
        "consume_rate_limit_quotas"
    )
    def test_rl_002_global_consumes_only_global_family(
        self,
        consume,
    ):
        consume_messaging_global_quota(
            user_id=self.user_id,
            origin="127.0.0.1",
        )

        quota_sets = consume.call_args.kwargs[
            "quota_sets"
        ]

        self.assertEqual(
            [item[0] for item in quota_sets],
            ["global"],
        )

    @patch(
        "modules.messaging.api.throttling."
        "consume_rate_limit_quotas"
    )
    def test_rl_003_regular_operation_includes_global(
        self,
        consume,
    ):
        consume_messaging_operation_quota(
            scope="read",
            user_id=self.user_id,
            origin="127.0.0.1",
            include_global=True,
        )

        quota_sets = consume.call_args.kwargs[
            "quota_sets"
        ]

        self.assertEqual(
            [item[0] for item in quota_sets],
            ["read", "global"],
        )

    @patch(
        "modules.messaging.api.throttling."
        "consume_rate_limit_quotas"
    )
    def test_rl_004_message_operation_can_exclude_global(
        self,
        consume,
    ):
        consume_messaging_operation_quota(
            scope="message_create",
            user_id=self.user_id,
            origin="127.0.0.1",
            include_global=False,
        )

        quota_sets = consume.call_args.kwargs[
            "quota_sets"
        ]

        self.assertEqual(
            [item[0] for item in quota_sets],
            ["message_create"],
        )

    def test_rl_005_unknown_scope_is_configuration_error(
        self,
    ):
        with self.assertRaises(
            ImproperlyConfigured
        ):
            consume_messaging_operation_quota(
                scope="unknown",
                user_id=self.user_id,
                origin="127.0.0.1",
            )

    @patch(
        "modules.messaging.api.throttling."
        "consume_messaging_global_quota"
    )
    def test_rl_006_post_message_throttle_consumes_global_only(
        self,
        consume_global,
    ):
        user = User(
            id=self.user_id,
            user_type=UserType.CHILD,
        )

        request = SimpleNamespace(
            method="POST",
            user=user,
            META={
                "REMOTE_ADDR": "127.0.0.1",
                "HTTP_X_FORWARDED_FOR": "203.0.113.99",
            },
        )

        view = SimpleNamespace(
            get_messaging_rate_scope=Mock(
                return_value="message_create"
            ),
        )

        allowed = (
            MessagingRateThrottle()
            .allow_request(
                request,
                view,
            )
        )

        self.assertTrue(allowed)

        consume_global.assert_called_once_with(
            user_id=self.user_id,
            origin="127.0.0.1",
        )

    @patch(
        "modules.messaging.api.throttling."
        "consume_messaging_operation_quota"
    )
    def test_rl_007_read_throttle_consumes_operation_and_global(
        self,
        consume_operation,
    ):
        user = User(
            id=self.user_id,
            user_type=UserType.CHILD,
        )

        request = SimpleNamespace(
            method="GET",
            user=user,
            META={
                "REMOTE_ADDR": "127.0.0.1",
            },
        )

        view = SimpleNamespace(
            get_messaging_rate_scope=Mock(
                return_value="read"
            ),
        )

        allowed = (
            MessagingRateThrottle()
            .allow_request(
                request,
                view,
            )
        )

        self.assertTrue(allowed)

        consume_operation.assert_called_once_with(
            scope="read",
            user_id=self.user_id,
            origin="127.0.0.1",
            include_global=True,
        )

    @patch(
        "modules.messaging.api.throttling._redis_client"
    )
    def test_rl_008_exhausted_quota_returns_429(
        self,
        client_factory,
    ):
        client = Mock()
        client.eval.return_value = [
            0,
            2100,
        ]
        client_factory.return_value = client

        with self.assertRaises(
            Throttled
        ) as context:
            consume_messaging_global_quota(
                user_id=self.user_id,
                origin="127.0.0.1",
            )

        self.assertEqual(
            context.exception.status_code,
            429,
        )
        self.assertEqual(
            context.exception.wait,
            3,
        )

    @patch(
        "modules.messaging.api.throttling._redis_client"
    )
    def test_rl_009_redis_failure_fails_closed(
        self,
        client_factory,
    ):
        client = Mock()
        client.eval.side_effect = (
            RedisConnectionError(
                "Redis no disponible"
            )
        )
        client_factory.return_value = client

        with self.assertRaises(
            MessagingRateLimitUnavailable
        ) as context:
            consume_messaging_global_quota(
                user_id=self.user_id,
                origin="127.0.0.1",
            )

        self.assertEqual(
            context.exception.status_code,
            503,
        )
        self.assertNotIn(
            "Redis no disponible",
            str(context.exception.detail),
        )

    @patch(
        "modules.messaging.api.throttling._redis_client"
    )
    def test_rl_010_identifiers_are_not_stored_raw(
        self,
        client_factory,
    ):
        client = Mock()
        client.eval.return_value = [1, 0]
        client_factory.return_value = client

        consume_messaging_operation_quota(
            scope="read",
            user_id=self.user_id,
            origin="2001:db8::1",
        )

        args = client.eval.call_args.args
        key_count = args[1]
        keys = args[
            2:2 + key_count
        ]

        self.assertEqual(
            key_count,
            4,
        )

        for key in keys:
            self.assertNotIn(
                str(self.user_id),
                key,
            )
            self.assertNotIn(
                "2001:db8::1",
                key,
            )
