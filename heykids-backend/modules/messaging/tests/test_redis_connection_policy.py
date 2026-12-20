"""Network-independent regression tests for Redis connection policy."""

import json
import os

from unittest.mock import patch

from django.conf import settings
from django.test import SimpleTestCase

from redis import Redis
from redis.exceptions import (
    RedisError,
    ConnectionError,
)

from channels_redis.utils import create_pool

from core.health import health_check

from modules.common.rate_limiting import (
    get_rate_limit_redis_client,
)

from modules.common.redis_policy import (
    InvalidRedisURL,
    channels_redis_host,
    sync_redis_options,
    validate_redis_url,
)

from modules.messaging import (
    ws_auth,
    ws_leases,
    ws_continuity,
)


TEST_URL = "redis://redis:6379/1"
CHANNEL_URL = "redis://redis:6379/0"


def retry_count(retry):
    getter = getattr(retry, "get_retries", None)

    if callable(getter):
        return getter()

    return retry._retries


class RedisConnectionPolicyTests(SimpleTestCase):

    def assert_sync_policy(self, client, *, health=False):

        pool = client.connection_pool

        self.assertEqual(
            pool.max_connections,
            1 if health else 16,
        )

        options = pool.connection_kwargs

        self.assertEqual(
            options["socket_connect_timeout"], 1
        )

        self.assertEqual(
            options["socket_timeout"], 1
        )

        self.assertTrue(
            options["socket_keepalive"]
        )

        self.assertEqual(
            options["health_check_interval"], 0
        )

        self.assertEqual(
            options["decode_responses"],
            not health,
        )

        self.assertEqual(
            retry_count(options["retry"]), 0
        )

        self.assertFalse(pool.maint_notifications_enabled())

    def test_sync_effective_pool_configuration(self):

        with Redis.from_url(
            TEST_URL,
            **sync_redis_options(),
        ) as client:

            self.assert_sync_policy(client)

    def test_health_effective_pool_configuration(self):
        from core.health import _health_redis_options

        with patch.dict(os.environ, R09_HEALTH_ENV, clear=True):
            with patch(
                "core.health._read_health_password",
                return_value=R09_HEALTH_PASSWORD,
            ):
                options = _health_redis_options()

        with Redis(
            **options,
            **sync_redis_options(health=True),
        ) as client:
            self.assert_sync_policy(client, health=True)

            self.assertTrue(client.auto_close_connection_pool)

            self.assertEqual(
                client.connection_pool.connection_kwargs["username"],
                R09_HEALTH_ENV["REDIS_HEALTH_USERNAME"],
            )

    def test_each_policy_has_independent_objects(self):

        first = sync_redis_options()
        second = sync_redis_options()

        self.assertIsNot(
            first["retry"],
            second["retry"],
        )

        self.assertIsNot(
            first["maint_notifications_config"],
            second["maint_notifications_config"],
        )

        first_async = channels_redis_host(CHANNEL_URL)
        second_async = channels_redis_host(CHANNEL_URL)

        self.assertIsNot(
            first_async["retry"],
            second_async["retry"],
        )

    def test_valid_urls_are_preserved(self):

        for url in (
            TEST_URL,
            CHANNEL_URL,
            "redis://localhost",
            "rediss://redis:6380/1",
            "redis://user:synthetic%3F%23@redis:6379/1",
        ):

            with self.subTest(url=url):

                self.assertEqual(
                    validate_redis_url(url),
                    url,
                )

    def test_url_overrides_are_rejected(self):

        for suffix in (
            "?socket_timeout=60",
            "?socket_connect_timeout=60",
            "?max_connections=1000",
            "?db=0",
            "?retry_on_timeout=True",
            "?protocol=2",
            "?decode_responses=False",
            "?",
            "#fragment",
        ):

            with self.subTest(suffix=suffix):

                with self.assertRaises(InvalidRedisURL):

                    validate_redis_url(
                        TEST_URL + suffix
                    )

                with self.assertRaises(InvalidRedisURL):

                    channels_redis_host(
                        CHANNEL_URL + suffix
                    )

    def test_invalid_urls_fail_closed(self):

        for url in (
            None,
            "",
            "http://redis:6379/1",
            "redis:///1",
            "redis://redis:invalid/1",
            "redis://redis:0/1",
            "redis://redis:6379/invalid",
            "redis://redis:6379/1\n",
        ):

            with self.subTest(url=url):

                with self.assertRaises(RedisError):

                    validate_redis_url(url)

    def test_invalid_url_error_does_not_expose_credentials(self):

        marker = "synthetic-private-marker"

        url = (
            f"redis://user:{marker}@redis:6379/1"
            "?socket_timeout=60"
        )

        with self.assertRaises(InvalidRedisURL) as caught:

            validate_redis_url(url)

        self.assertNotIn(
            marker,
            str(caught.exception),
        )

        self.assertNotIn(
            url,
            str(caught.exception),
        )

    def test_application_factories_enforce_policy(self):

        factories = (
            get_rate_limit_redis_client,
            ws_auth._redis_client,
            ws_leases._redis_client,
            ws_continuity._redis_client,
        )

        clients = []

        try:

            for factory in factories:

                factory.cache_clear()

                client = factory(TEST_URL)

                clients.append(client)

                self.assert_sync_policy(client)

                self.assertIs(
                    client,
                    factory(TEST_URL),
                )

                with self.assertRaises(InvalidRedisURL):

                    factory(
                        TEST_URL + "?max_connections=1000"
                    )

            self.assertEqual(
                len({
                    id(client.connection_pool)
                    for client in clients
                }),
                len(factories),
            )

        finally:

            for client in clients:
                client.close()

            for factory in factories:
                factory.cache_clear()

    def test_rate_limit_identities_do_not_share_pool(self):

        factory = get_rate_limit_redis_client

        factory.cache_clear()

        contacts = None
        messaging = None

        try:

            contacts = factory(
                "redis://contacts:synthetic@redis:6379/1"
            )

            messaging = factory(
                "redis://messaging:synthetic@redis:6379/1"
            )

            self.assertIsNot(
                contacts.connection_pool,
                messaging.connection_pool,
            )

            self.assert_sync_policy(contacts)
            self.assert_sync_policy(messaging)

        finally:

            if contacts is not None:
                contacts.close()

            if messaging is not None:
                messaging.close()

            factory.cache_clear()

    async def test_channels_effective_async_configuration(self):

        host = channels_redis_host(CHANNEL_URL)

        pool = create_pool(host)

        try:

            self.assertEqual(
                pool.max_connections, 64
            )

            options = pool.connection_kwargs

            self.assertEqual(
                options["socket_connect_timeout"], 1
            )

            self.assertEqual(
                options["socket_timeout"], 10
            )

            self.assertTrue(
                options["socket_keepalive"]
            )

            self.assertFalse(
                options["decode_responses"]
            )

            self.assertEqual(
                retry_count(options["retry"]), 0
            )

            self.assertFalse(pool.maint_notifications_enabled())

        finally:

            await pool.disconnect()

    def test_channels_settings_preserve_functional_contract(self):

        config = settings.CHANNEL_LAYERS["default"]

        self.assertEqual(
            config["BACKEND"],
            "channels_redis.core.RedisChannelLayer",
        )

        options = config["CONFIG"]

        self.assertEqual(options["capacity"], 100)
        self.assertEqual(options["expiry"], 60)
        self.assertEqual(options["group_expiry"], 120)

        self.assertEqual(
            options["prefix"],
            settings.CHANNEL_LAYER_PREFIX,
        )

        self.assertEqual(len(options["hosts"]), 1)

        host = options["hosts"][0]

        self.assertEqual(
            host["address"],
            settings.CHANNEL_LAYER_REDIS_URL,
        )

        self.assertEqual(host["max_connections"], 64)

        self.assertEqual(
            retry_count(host["retry"]), 0
        )

        self.assertEqual(
            host["socket_timeout"], 10
        )

        self.assertIs(
            host["maint_notifications_config"].enabled,
            False,
        )

    @patch("core.health.redis.Redis")
    @patch("core.health._check_postgres")
    def test_health_success_closes_redis_client(self, postgres, factory):
        context = factory.return_value
        redis_client = context.__enter__.return_value

        redis_client.ping.return_value = True

        with patch.dict(os.environ, R09_HEALTH_ENV, clear=True):
            with patch(
                "core.health._read_health_password",
                return_value=R09_HEALTH_PASSWORD,
            ) as reader:
                response = health_check(None)

        self.assertEqual(response.status_code, 200)

        self.assertEqual(
            json.loads(response.content),
            {
                "status": "ok",
                "services": {
                    "django": "ok",
                    "postgres": "ok",
                    "redis": "ok",
                },
            },
        )

        reader.assert_called_once_with(
            R09_HEALTH_ENV["REDIS_HEALTH_PASSWORD_FILE"]
        )

        factory.assert_called_once()
        context.__enter__.assert_called_once()
        context.__exit__.assert_called_once_with(None, None, None)

        self.assertEqual(factory.call_args.args, ())

        kwargs = factory.call_args.kwargs

        self.assertEqual(kwargs["username"], R09_HEALTH_ENV["REDIS_HEALTH_USERNAME"])
        self.assertEqual(kwargs["password"], R09_HEALTH_PASSWORD)
        self.assertEqual(kwargs["host"], "redis")
        self.assertEqual(kwargs["port"], 6379)
        self.assertEqual(kwargs["db"], 0)
        self.assertIs(kwargs["ssl"], False)

        self.assertEqual(kwargs["max_connections"], 1)
        self.assertEqual(kwargs["socket_connect_timeout"], 1)
        self.assertEqual(kwargs["socket_timeout"], 1)
        self.assertEqual(kwargs["health_check_interval"], 0)
        self.assertEqual(retry_count(kwargs["retry"]), 0)

        self.assertTrue(kwargs["socket_keepalive"])
        self.assertFalse(kwargs["decode_responses"])

        self.assertIs(
            kwargs["maint_notifications_config"].enabled,
            False,
        )

    @patch("core.health.redis.Redis")
    @patch("core.health._check_postgres")
    def test_health_failure_closes_redis_client(self, postgres, factory):
        context = factory.return_value
        context.__exit__.return_value = False

        redis_client = context.__enter__.return_value

        redis_client.ping.side_effect = ConnectionError(
            "Synthetic Redis failure"
        )

        with patch.dict(os.environ, R09_HEALTH_ENV, clear=True):
            with patch(
                "core.health._read_health_password",
                return_value=R09_HEALTH_PASSWORD,
            ):
                response = health_check(None)

        self.assertEqual(response.status_code, 503)

        self.assertEqual(
            json.loads(response.content),
            {
                "status": "degraded",
                "services": {
                    "django": "ok",
                    "postgres": "ok",
                    "redis": "error",
                },
            },
        )

        factory.assert_called_once()
        context.__exit__.assert_called_once()

    @patch("core.health.redis.Redis")
    @patch("core.health._check_postgres")
    def test_health_rejects_url_policy_override(self, postgres, factory):
        cases = (
            {
                **R09_HEALTH_ENV,
                "REDIS_HEALTH_URL":
                    "redis://redis:6379/0?socket_timeout=60",
            },
            {
                **R09_HEALTH_ENV,
                "REDIS_HEALTH_HOST":
                    "redis?socket_timeout=60",
            },
        )

        for index, environment in enumerate(cases):
            with self.subTest(case=index):
                factory.reset_mock()

                with patch.dict(os.environ, environment, clear=True):
                    with patch(
                        "core.health._read_health_password",
                        return_value=R09_HEALTH_PASSWORD,
                    ) as reader:
                        response = health_check(None)

                self.assertEqual(response.status_code, 503)
                factory.assert_not_called()
                reader.assert_not_called()


    def test_sync_maintenance_enabled_positive_control(self):

        from redis.maint_notifications import (
            MaintNotificationsConfig,
        )

        with Redis.from_url(
            TEST_URL,
            protocol=3,
            maint_notifications_config=(
                MaintNotificationsConfig(enabled=True)
            ),
        ) as client:

            self.assertTrue(
                client.connection_pool
                .maint_notifications_enabled()
            )

    async def test_async_maintenance_enabled_positive_control(self):

        from redis.maint_notifications import (
            MaintNotificationsConfig,
        )

        host = channels_redis_host(CHANNEL_URL)

        host["protocol"] = 3

        host["maint_notifications_config"] = (
            MaintNotificationsConfig(enabled=True)
        )

        pool = create_pool(host)

        try:

            self.assertTrue(
                pool.maint_notifications_enabled()
            )

        finally:

            await pool.disconnect()


# Synthetic R09 health configuration.
R09_HEALTH_PASSWORD = "a" * 64

R09_HEALTH_ENV = {
    "REDIS_HEALTH_USERNAME": "heykids_r09_health",
    "REDIS_HEALTH_HOST": "redis",
    "REDIS_HEALTH_PORT": "6379",
    "REDIS_HEALTH_DB": "0",
    "REDIS_HEALTH_SCHEME": "redis",
    "REDIS_HEALTH_PASSWORD_FILE":
        "/run/secrets/redis-health-password",
}
