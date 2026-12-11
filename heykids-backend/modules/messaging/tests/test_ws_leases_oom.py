"""Regression coverage for Redis OOM handling in WebSocket leases.

The real OOM test is deliberately opt-in and must only run against
an isolated, disposable Redis QA instance.
"""

import os

from contextlib import ExitStack
from unittest import skipUnless
from unittest.mock import patch
from urllib.parse import urlsplit
from uuid import uuid4

from django.conf import settings
from django.test import SimpleTestCase

from redis import Redis
from redis.exceptions import OutOfMemoryError
from redis.maint_notifications import MaintNotificationsConfig

from modules.messaging import ws_leases


class WSLeaseLuaOOMPolicyTests(SimpleTestCase):

    def test_admission_declares_lua_flags(self):
        self.assertTrue(
            ws_leases._ADMIT_LEASE_LUA.startswith("#!lua\n")
        )

    def test_renewal_declares_lua_flags(self):
        self.assertTrue(
            ws_leases._RENEW_LEASE_LUA.startswith("#!lua\n")
        )


class WSLeaseRealOOMTests(SimpleTestCase):

    @skipUnless(
        os.environ.get("HEYKIDS_REDIS_OOM_QA") == "1",
        "Requires an explicitly enabled, isolated Redis QA instance.",
    )
    def test_real_oom_rejects_allocation_and_allows_release(self):

        admin_url = os.environ[
            "HEYKIDS_REDIS_OOM_QA_ADMIN_URL"
        ]

        runtime_url = settings.MESSAGING_WS_REDIS_URL

        admin_parts = urlsplit(admin_url)
        runtime_parts = urlsplit(runtime_url)

        # Reject unexpected deployment targets.

        self.assertEqual(admin_parts.scheme, "redis")
        self.assertEqual(runtime_parts.scheme, "redis")

        self.assertEqual(admin_parts.hostname, "redis")
        self.assertEqual(runtime_parts.hostname, "redis")

        self.assertEqual(admin_parts.port, 6379)
        self.assertEqual(runtime_parts.port, 6379)

        self.assertEqual(admin_parts.path, "/0")
        self.assertEqual(runtime_parts.path, "/1")

        # Reject query-string database overrides.
        self.assertFalse(admin_parts.query)
        self.assertFalse(runtime_parts.query)

        self.assertTrue(admin_parts.username)
        self.assertTrue(runtime_parts.username)

        self.assertTrue(admin_parts.password)
        self.assertTrue(runtime_parts.password)

        self.assertNotEqual(
            admin_parts.username,
            runtime_parts.username,
        )

        original_from_url = Redis.from_url

        def qa_from_url(*args, **kwargs):
            kwargs["maint_notifications_config"] = (
                MaintNotificationsConfig(enabled=False)
            )

            return original_from_url(*args, **kwargs)

        def lease_scores(observer, lease):
            return (
                observer.zscore(
                    lease.user_key,
                    lease.connection_id,
                ),
                observer.zscore(
                    lease.origin_key,
                    lease.connection_id,
                ),
            )

        with ExitStack() as stack:

            admin = stack.enter_context(
                qa_from_url(
                    admin_url,
                    socket_connect_timeout=2,
                    socket_timeout=5,
                    decode_responses=True,
                )
            )

            observer = stack.enter_context(
                qa_from_url(
                    admin_parts._replace(path="/1").geturl(),
                    socket_connect_timeout=2,
                    socket_timeout=5,
                    decode_responses=True,
                )
            )

            # Administrative safeguards. No configuration changes
            # may occur before these checks succeed.

            self.assertTrue(admin.ping())

            # Verify the effective database selected by Redis.
            self.assertEqual(
                int(admin.client_info()["db"]),
                0,
            )

            self.assertEqual(
                int(observer.client_info()["db"]),
                1,
            )

            self.assertEqual(
                admin.config_get("save")["save"],
                "",
            )

            self.assertEqual(
                admin.config_get("appendonly")["appendonly"],
                "no",
            )

            self.assertFalse(
                admin.info("keyspace"),
                "Redis QA must contain no existing keys.",
            )

            old_limit = int(
                admin.config_get("maxmemory")["maxmemory"]
            )

            old_policy = admin.config_get(
                "maxmemory-policy"
            )["maxmemory-policy"]

            self.assertEqual(old_limit, 0)
            self.assertEqual(old_policy, "noeviction")

            initial_evictions = int(
                admin.info("stats")["evicted_keys"]
            )

            stack.enter_context(
                patch.object(
                    Redis,
                    "from_url",
                    new=staticmethod(qa_from_url),
                )
            )

            cached_factory = ws_leases._redis_client

            cache_clear = getattr(
                cached_factory,
                "cache_clear",
                None,
            )

            if cache_clear is not None:
                cache_clear()
                stack.callback(cache_clear)

            runtime_client = cached_factory(runtime_url)
            stack.callback(runtime_client.close)

            baseline_user = uuid4()
            rejected_user = uuid4()

            baseline_origin = "192.0.2.101"
            rejected_origin = "192.0.2.102"

            baseline_keys = ws_leases._lease_keys(
                user_id=baseline_user,
                origin=baseline_origin,
            )

            rejected_keys = ws_leases._lease_keys(
                user_id=rejected_user,
                origin=rejected_origin,
            )

            tracked_keys = tuple(
                sorted(set(baseline_keys + rejected_keys))
            )

            self.assertEqual(
                observer.exists(*tracked_keys),
                0,
            )

            try:

                # 1. Normal admission and renewal.

                lease = ws_leases.admit_ws_connection(
                    user_id=baseline_user,
                    origin=baseline_origin,
                )

                self.assertIsNotNone(lease)

                self.assertTrue(
                    ws_leases.renew_ws_connection(
                        lease=lease,
                    )
                )

                original_scores = lease_scores(
                    observer,
                    lease,
                )

                self.assertTrue(
                    all(
                        score is not None
                        for score in original_scores
                    )
                )

                # 2. Force a bounded Redis OOM condition.

                forced_limit = 1024 * 1024

                admin.config_set(
                    "maxmemory",
                    forced_limit,
                )

                memory = admin.info("memory")

                accounted_memory = (
                    int(memory["used_memory"])
                    - int(
                        memory.get(
                            "mem_not_counted_for_evict",
                            0,
                        )
                    )
                )

                self.assertEqual(
                    int(memory["maxmemory"]),
                    forced_limit,
                )

                self.assertGreater(
                    accounted_memory,
                    forced_limit + 262144,
                )

                # 3. Admission must fail without allocating keys.

                with self.assertRaises(
                    ws_leases.WSLeaseUnavailableError
                ) as admission_error:

                    ws_leases.admit_ws_connection(
                        user_id=rejected_user,
                        origin=rejected_origin,
                    )

                self.assertIsInstance(
                    admission_error.exception.__cause__,
                    OutOfMemoryError,
                )

                self.assertEqual(
                    observer.exists(*rejected_keys),
                    0,
                )

                # 4. Renewal must fail without modifying scores.

                with self.assertRaises(
                    ws_leases.WSLeaseUnavailableError
                ) as renewal_error:

                    ws_leases.renew_ws_connection(
                        lease=lease,
                    )

                self.assertIsInstance(
                    renewal_error.exception.__cause__,
                    OutOfMemoryError,
                )

                self.assertEqual(
                    lease_scores(observer, lease),
                    original_scores,
                )

                # 5. Resource release must remain available.

                ws_leases.release_ws_connection(
                    lease=lease,
                )

                self.assertEqual(
                    lease_scores(observer, lease),
                    (None, None),
                )

                self.assertEqual(
                    int(admin.info("stats")["evicted_keys"]),
                    initial_evictions,
                )

                # 6. Restore normal memory policy and recover.

                admin.config_set(
                    "maxmemory",
                    old_limit,
                )

                recovered = ws_leases.admit_ws_connection(
                    user_id=rejected_user,
                    origin=rejected_origin,
                )

                self.assertIsNotNone(recovered)

                self.assertTrue(
                    ws_leases.renew_ws_connection(
                        lease=recovered,
                    )
                )

                ws_leases.release_ws_connection(
                    lease=recovered,
                )

            finally:

                try:
                    admin.config_set(
                        "maxmemory",
                        old_limit,
                    )

                finally:
                    observer.delete(*tracked_keys)

                self.assertEqual(
                    int(
                        admin.config_get("maxmemory")[
                            "maxmemory"
                        ]
                    ),
                    old_limit,
                )

                self.assertEqual(
                    admin.config_get("maxmemory-policy")[
                        "maxmemory-policy"
                    ],
                    old_policy,
                )

                self.assertEqual(
                    observer.exists(*tracked_keys),
                    0,
                )
