import time
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest.mock import patch
from uuid import uuid4

from django.conf import settings
from django.test import SimpleTestCase

from redis import Redis

from rest_framework.exceptions import Throttled

from modules.contacts.api import throttling
from modules.contacts.api.throttling import (
    ContactRateLimitUnavailable,
    consume_contact_quota,
)


class ContactRedisRateLimitTests(SimpleTestCase):
    def setUp(self):
        self.prefix = (
            f"heykids:contacts:rl:test:{uuid4().hex}"
        )

        self.client = Redis.from_url(
            settings.CONTACTS_RATE_LIMIT_REDIS_URL,
            socket_connect_timeout=1,
            socket_timeout=1,
            decode_responses=True,
        )
        self.assertTrue(self.client.ping())

        self.addCleanup(self.client.close)
        self.addCleanup(self._cleanup_test_keys)

        prefix_patch = patch.object(
            throttling,
            "RATE_LIMIT_KEY_PREFIX",
            self.prefix,
        )
        client_patch = patch.object(
            throttling,
            "_redis_client",
            return_value=self.client,
        )
        global_user_patch = patch.object(
            throttling,
            "GLOBAL_USER_POLICY",
            (100, 60000),
        )
        global_origin_patch = patch.object(
            throttling,
            "GLOBAL_ORIGIN_POLICY",
            (1000, 60000),
        )

        for patcher in (
            prefix_patch,
            client_patch,
            global_user_patch,
            global_origin_patch,
        ):
            patcher.start()
            self.addCleanup(patcher.stop)

        self.user_a = uuid4()
        self.user_b = uuid4()

    def _cleanup_test_keys(self):
        # Solo elimina claves del prefijo aleatorio de este test.
        # Nunca utiliza FLUSHDB ni modifica otros contadores.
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
        scope="discovery_alias",
    ):
        return consume_contact_quota(
            scope=scope,
            user_id=user_id or self.user_a,
            origin=origin,
        )

    def test_redis_001_concurrent_requests_respect_capacity(self):
        policies = {
            "discovery_alias": (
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

        with patch.dict(throttling.RATE_POLICIES, policies):
            barrier = Barrier(12)

            with ThreadPoolExecutor(max_workers=12) as executor:
                futures = [
                    executor.submit(worker, barrier)
                    for _ in range(12)
                ]
                results = [
                    future.result(timeout=20)
                    for future in futures
                ]

        self.assertEqual(results.count("allowed"), 3)
        self.assertEqual(results.count("denied"), 9)

    def test_redis_002_denial_does_not_consume_other_quotas(self):
        policies = {
            "discovery_alias": (
                (2, 60000),
                (1, 60000),
            ),
        }

        with patch.dict(throttling.RATE_POLICIES, policies):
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

            # B tiene cuota propia, pero el origen ya está agotado.
            with self.assertRaises(Throttled):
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

            # La denegación no escribió parcialmente ninguna
            # de las cuatro cuotas.
            self.assertEqual(before, after)

            # B conserva su cuota y puede utilizar otro origen.
            self._consume(
                user_id=self.user_b,
                origin="2001:db8::2",
            )

    def test_redis_003_capacity_replenishes(self):
        policies = {
            "discovery_alias": (
                (1, 1000),
                (1, 1000),
            ),
        }

        with patch.dict(throttling.RATE_POLICIES, policies):
            self._consume()

            with self.assertRaises(Throttled):
                self._consume()

            time.sleep(1.2)

            self._consume()

    def test_redis_004_unavailable_connection_fails_closed(self):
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
                    ContactRateLimitUnavailable
                ) as context:
                    self._consume()

            self.assertEqual(
                context.exception.status_code,
                503,
            )
            self.assertNotIn(
                "127.0.0.1",
                str(context.exception.detail),
            )
        finally:
            unavailable.close()
