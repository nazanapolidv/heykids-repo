import time
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest.mock import patch
from uuid import uuid4

from django.conf import settings
from django.test import SimpleTestCase

from redis import Redis

from rest_framework.exceptions import Throttled

from modules.messaging.api import throttling
from modules.messaging.api.throttling import (
    MessagingRateLimitUnavailable,
    consume_messaging_operation_quota,
)


class MessagingRedisRateLimitTests(SimpleTestCase):
    def setUp(self):
        self.prefix = (
            "heykids:messaging:rl:test:"
            f"{uuid4().hex}"
        )

        self.client = Redis.from_url(
            settings.MESSAGING_RATE_LIMIT_REDIS_URL,
            socket_connect_timeout=1,
            socket_timeout=1,
            decode_responses=True,
        )

        self.assertTrue(
            self.client.ping()
        )

        self.addCleanup(
            self.client.close
        )
        self.addCleanup(
            self._cleanup_test_keys
        )

        patchers = (
            patch.object(
                throttling,
                "RATE_LIMIT_KEY_PREFIX",
                self.prefix,
            ),
            patch.object(
                throttling,
                "_redis_client",
                return_value=self.client,
            ),
            patch.object(
                throttling,
                "GLOBAL_USER_POLICY",
                (100, 60000),
            ),
            patch.object(
                throttling,
                "GLOBAL_ORIGIN_POLICY",
                (1000, 60000),
            ),
        )

        for patcher in patchers:
            patcher.start()
            self.addCleanup(
                patcher.stop
            )

        self.user_a = uuid4()
        self.user_b = uuid4()

    def _cleanup_test_keys(self):
        keys = list(
            self.client.scan_iter(
                match=f"{self.prefix}:*"
            )
        )

        if keys:
            self.client.delete(*keys)

    def _consume(
        self,
        *,
        user_id=None,
        origin="2001:db8::1",
        scope="read",
    ):
        return consume_messaging_operation_quota(
            scope=scope,
            user_id=(
                user_id
                or self.user_a
            ),
            origin=origin,
            include_global=True,
        )

    def test_redis_rl_001_concurrent_requests_respect_capacity(
        self,
    ):
        policies = {
            "read": (
                (3, 60000),
                (20, 60000),
            ),
        }

        def worker(barrier):
            barrier.wait(timeout=10)

            try:
                self._consume()
            except Throttled:
                return "denied"

            return "allowed"

        with patch.dict(
            throttling.RATE_POLICIES,
            policies,
            clear=False,
        ):
            barrier = Barrier(12)

            with ThreadPoolExecutor(
                max_workers=12
            ) as executor:
                futures = [
                    executor.submit(
                        worker,
                        barrier,
                    )
                    for _ in range(12)
                ]

                results = [
                    future.result(
                        timeout=20
                    )
                    for future in futures
                ]

        self.assertEqual(
            results.count("allowed"),
            3,
        )
        self.assertEqual(
            results.count("denied"),
            9,
        )

    def test_redis_rl_002_denial_has_no_partial_consumption(
        self,
    ):
        policies = {
            "read": (
                (2, 60000),
                (1, 60000),
            ),
        }

        with patch.dict(
            throttling.RATE_POLICIES,
            policies,
            clear=False,
        ):
            self._consume(
                user_id=self.user_a,
                origin="2001:db8::1",
            )

            before = {
                key: self.client.get(key)
                for key in self.client.scan_iter(
                    match=f"{self.prefix}:*"
                )
            }

            with self.assertRaises(
                Throttled
            ):
                self._consume(
                    user_id=self.user_b,
                    origin="2001:db8::1",
                )

            after = {
                key: self.client.get(key)
                for key in self.client.scan_iter(
                    match=f"{self.prefix}:*"
                )
            }

            self.assertEqual(
                before,
                after,
            )

            self._consume(
                user_id=self.user_b,
                origin="2001:db8::2",
            )

    def test_redis_rl_003_capacity_replenishes(
        self,
    ):
        policies = {
            "read": (
                (1, 1000),
                (1, 1000),
            ),
        }

        with patch.dict(
            throttling.RATE_POLICIES,
            policies,
            clear=False,
        ):
            self._consume()

            with self.assertRaises(
                Throttled
            ):
                self._consume()

            time.sleep(1.2)

            self._consume()

    def test_redis_rl_004_unavailable_fails_closed(
        self,
    ):
        unavailable = Redis.from_url(
            "redis://127.0.0.1:1/0",
            socket_connect_timeout=0.2,
            socket_timeout=0.2,
            decode_responses=True,
        )

        try:
            with patch.object(
                throttling,
                "_redis_client",
                return_value=unavailable,
            ):
                with self.assertRaises(
                    MessagingRateLimitUnavailable
                ) as context:
                    self._consume()

            self.assertEqual(
                context.exception.status_code,
                503,
            )
        finally:
            unavailable.close()
