from types import SimpleNamespace
from unittest.mock import Mock, patch
from uuid import uuid4

from django.core.exceptions import ImproperlyConfigured
from django.test import SimpleTestCase

from redis.exceptions import ConnectionError as RedisConnectionError

from rest_framework.exceptions import Throttled

from modules.accounts.models import User, UserType
from modules.contacts.api.throttling import (
    ContactRateLimitUnavailable,
    ContactsRateThrottle,
    consume_contact_quota,
)


class ContactRateThrottleTests(SimpleTestCase):
    def setUp(self):
        self.user_id = uuid4()

    @patch("modules.contacts.api.throttling._redis_client")
    def test_throttle_001_consumes_four_quotas(self, client_factory):
        client = Mock()
        client.eval.return_value = [1, 0]
        client_factory.return_value = client

        consume_contact_quota(
            scope="discovery_alias",
            user_id=self.user_id,
            origin="127.0.0.1",
        )

        args = client.eval.call_args.args

        self.assertEqual(args[1], 4)

        keys = args[2:6]
        self.assertEqual(len(set(keys)), 4)

        for key in keys:
            self.assertNotIn(str(self.user_id), key)
            self.assertNotIn("127.0.0.1", key)

    @patch("modules.contacts.api.throttling._redis_client")
    def test_throttle_002_exhausted_quota_returns_429(self, client_factory):
        client = Mock()
        client.eval.return_value = [0, 2100]
        client_factory.return_value = client

        with self.assertRaises(Throttled) as context:
            consume_contact_quota(
                scope="discovery_alias",
                user_id=self.user_id,
                origin="127.0.0.1",
            )

        self.assertEqual(context.exception.status_code, 429)
        self.assertEqual(context.exception.wait, 3)

    @patch("modules.contacts.api.throttling._redis_client")
    def test_throttle_003_redis_failure_fails_closed(self, client_factory):
        client = Mock()
        client.eval.side_effect = RedisConnectionError(
            "Redis no disponible"
        )
        client_factory.return_value = client

        with self.assertRaises(ContactRateLimitUnavailable) as context:
            consume_contact_quota(
                scope="discovery_alias",
                user_id=self.user_id,
                origin="127.0.0.1",
            )

        self.assertEqual(context.exception.status_code, 503)
        self.assertNotIn(
            "Redis no disponible",
            str(context.exception.detail),
        )

    def test_throttle_004_unknown_scope_is_configuration_error(self):
        with self.assertRaises(ImproperlyConfigured):
            consume_contact_quota(
                scope="unknown",
                user_id=self.user_id,
                origin="127.0.0.1",
            )

    def test_throttle_005_invalid_origin_fails_closed(self):
        with self.assertRaises(ContactRateLimitUnavailable):
            consume_contact_quota(
                scope="discovery_alias",
                user_id=self.user_id,
                origin="not-an-ip",
            )

    @patch("modules.contacts.api.throttling.consume_contact_quota")
    def test_throttle_006_ignores_untrusted_forwarded_headers(self, consume):
        user = User(
            id=self.user_id,
            user_type=UserType.CHILD,
        )

        request = SimpleNamespace(
            user=user,
            META={
                "REMOTE_ADDR": "127.0.0.1",
                "HTTP_X_FORWARDED_FOR": "203.0.113.99",
            },
        )
        view = SimpleNamespace(
            contact_rate_scope="discovery_alias",
        )

        allowed = ContactsRateThrottle().allow_request(
            request,
            view,
        )

        self.assertTrue(allowed)
        consume.assert_called_once_with(
            scope="discovery_alias",
            user_id=self.user_id,
            origin="127.0.0.1",
        )
