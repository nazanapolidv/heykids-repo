import time
from concurrent.futures import (
    ThreadPoolExecutor,
)
from threading import Barrier
from unittest.mock import patch
from uuid import uuid4

from django.conf import settings
from django.test import SimpleTestCase

from redis import Redis

from modules.messaging import ws_leases
from modules.messaging.ws_leases import (
    WSLeaseUnavailableError,
    admit_ws_connection,
    release_ws_connection,
    renew_ws_connection,
)


class MessagingWebSocketLeaseTests(
    SimpleTestCase
):
    def setUp(self):
        self.prefix = (
            "heykids:messaging:"
            "ws-lease:test:"
            f"{uuid4().hex}"
        )

        self.client = Redis.from_url(
            settings.MESSAGING_WS_REDIS_URL,
            socket_connect_timeout=1,
            socket_timeout=1,
            decode_responses=True,
        )

        self.assertTrue(
            self.client.ping()
        )

        patchers = (
            patch.object(
                ws_leases,
                "WS_LEASE_KEY_PREFIX",
                self.prefix,
            ),
            patch.object(
                ws_leases,
                "_redis_client",
                return_value=self.client,
            ),
        )

        for patcher in patchers:
            patcher.start()
            self.addCleanup(
                patcher.stop
            )

        self.addCleanup(
            self._cleanup
        )
        self.addCleanup(
            self.client.close
        )

    def _cleanup(self):
        keys = list(
            self.client.scan_iter(
                match=f"{self.prefix}:*"
            )
        )

        if keys:
            self.client.delete(*keys)

    def test_ws_lease_001_admission_uses_pseudonymous_indexes(
        self,
    ):
        user_id = uuid4()
        origin = "2001:db8::10"

        lease = admit_ws_connection(
            user_id=user_id,
            origin=origin,
        )

        self.assertIsNotNone(lease)

        self.assertNotIn(
            str(user_id),
            lease.user_key,
        )
        self.assertNotIn(
            origin,
            lease.origin_key,
        )

        self.assertEqual(
            self.client.zcard(
                lease.user_key
            ),
            1,
        )
        self.assertEqual(
            self.client.zcard(
                lease.origin_key
            ),
            1,
        )

        self.assertIsNotNone(
            self.client.zscore(
                lease.user_key,
                lease.connection_id,
            )
        )
        self.assertIsNotNone(
            self.client.zscore(
                lease.origin_key,
                lease.connection_id,
            )
        )

    def test_ws_lease_002_sixth_connection_for_child_is_denied(
        self,
    ):
        user_id = uuid4()

        leases = [
            admit_ws_connection(
                user_id=user_id,
                origin=(
                    f"192.0.2.{index}"
                ),
            )
            for index in range(1, 6)
        ]

        self.assertTrue(
            all(
                lease is not None
                for lease in leases
            )
        )

        denied = admit_ws_connection(
            user_id=user_id,
            origin="192.0.2.200",
        )

        self.assertIsNone(denied)

    def test_ws_lease_003_origin_capacity_is_enforced(
        self,
    ):
        origin = "198.51.100.20"

        with patch.object(
            ws_leases,
            "WS_LEASE_ORIGIN_LIMIT",
            3,
        ):
            admitted = [
                admit_ws_connection(
                    user_id=uuid4(),
                    origin=origin,
                )
                for _ in range(3)
            ]

            denied = (
                admit_ws_connection(
                    user_id=uuid4(),
                    origin=origin,
                )
            )

        self.assertTrue(
            all(
                lease is not None
                for lease in admitted
            )
        )
        self.assertIsNone(denied)

    def test_ws_lease_004_denial_has_no_partial_consumption(
        self,
    ):
        origin_a = "203.0.113.10"
        origin_b = "203.0.113.11"

        user_a = uuid4()
        user_b = uuid4()

        with patch.object(
            ws_leases,
            "WS_LEASE_ORIGIN_LIMIT",
            1,
        ):
            first = admit_ws_connection(
                user_id=user_a,
                origin=origin_a,
            )
            self.assertIsNotNone(first)

            denied = admit_ws_connection(
                user_id=user_b,
                origin=origin_a,
            )
            self.assertIsNone(denied)

            # Si la denegación hubiese consumido
            # parcialmente el índice del CHILD,
            # esta admisión podría fallar con user limit 1.
            with patch.object(
                ws_leases,
                "WS_LEASE_USER_LIMIT",
                1,
            ):
                admitted = (
                    admit_ws_connection(
                        user_id=user_b,
                        origin=origin_b,
                    )
                )

        self.assertIsNotNone(admitted)

    def test_ws_lease_005_release_frees_capacity(
        self,
    ):
        user_id = uuid4()

        with patch.object(
            ws_leases,
            "WS_LEASE_USER_LIMIT",
            1,
        ):
            first = admit_ws_connection(
                user_id=user_id,
                origin="192.0.2.10",
            )
            self.assertIsNotNone(first)

            denied = admit_ws_connection(
                user_id=user_id,
                origin="192.0.2.11",
            )
            self.assertIsNone(denied)

            release_ws_connection(
                lease=first
            )

            replacement = (
                admit_ws_connection(
                    user_id=user_id,
                    origin="192.0.2.12",
                )
            )

        self.assertIsNotNone(
            replacement
        )

    def test_ws_lease_006_expired_lease_does_not_hold_capacity(
        self,
    ):
        user_id = uuid4()

        with (
            patch.object(
                ws_leases,
                "WS_LEASE_USER_LIMIT",
                1,
            ),
            patch.object(
                ws_leases,
                "WS_LEASE_TTL_MS",
                300,
            ),
        ):
            first = admit_ws_connection(
                user_id=user_id,
                origin="198.51.100.10",
            )
            self.assertIsNotNone(first)

            denied = admit_ws_connection(
                user_id=user_id,
                origin="198.51.100.11",
            )
            self.assertIsNone(denied)

            time.sleep(0.45)

            replacement = (
                admit_ws_connection(
                    user_id=user_id,
                    origin="198.51.100.12",
                )
            )

        self.assertIsNotNone(
            replacement
        )

    def test_ws_lease_007_renewal_never_recreates_partial_lease(
        self,
    ):
        with patch.object(
            ws_leases,
            "WS_LEASE_TTL_MS",
            600,
        ):
            lease = admit_ws_connection(
                user_id=uuid4(),
                origin="203.0.113.30",
            )
            self.assertIsNotNone(lease)

            time.sleep(0.25)

            self.assertTrue(
                renew_ws_connection(
                    lease=lease
                )
            )

            # Simulamos pérdida parcial de Redis.
            self.client.delete(
                lease.origin_key
            )

            self.assertFalse(
                renew_ws_connection(
                    lease=lease
                )
            )

        # La mitad sobreviviente también fue retirada.
        self.assertIsNone(
            self.client.zscore(
                lease.user_key,
                lease.connection_id,
            )
        )

    def test_ws_lease_008_concurrent_admission_is_atomic(
        self,
    ):
        user_id = uuid4()
        barrier = Barrier(12)

        def worker(index):
            barrier.wait(timeout=10)

            return admit_ws_connection(
                user_id=user_id,
                origin=(
                    f"2001:db8::{index + 1}"
                ),
            )

        with ThreadPoolExecutor(
            max_workers=12
        ) as executor:
            futures = [
                executor.submit(
                    worker,
                    index,
                )
                for index in range(12)
            ]

            results = [
                future.result(
                    timeout=20
                )
                for future in futures
            ]

        admitted = [
            lease
            for lease in results
            if lease is not None
        ]

        self.assertEqual(
            len(admitted),
            5,
        )

        user_keys = {
            lease.user_key
            for lease in admitted
        }

        self.assertEqual(
            len(user_keys),
            1,
        )

        user_key = next(
            iter(user_keys)
        )

        self.assertEqual(
            self.client.zcard(
                user_key
            ),
            5,
        )

    def test_ws_lease_009_redis_unavailable_fails_closed(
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
                ws_leases,
                "_redis_client",
                return_value=unavailable,
            ):
                with self.assertRaises(
                    WSLeaseUnavailableError
                ):
                    admit_ws_connection(
                        user_id=uuid4(),
                        origin="192.0.2.50",
                    )
        finally:
            unavailable.close()
