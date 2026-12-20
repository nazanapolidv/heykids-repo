"""R09 backend health security tests - private file contract."""

import json
import os
import tempfile

from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from django.test import SimpleTestCase

from core.health import (
    _check_postgres,
    _health_redis_options,
    _read_health_password,
    health_check,
)


# Synthetic unit-test fixtures only.
USER = "heykids_r09_health"
PASSWORD = "a" * 64

SECRET_PATH = "/run/secrets/redis-health-password"

HEALTH_ENV = {
    "REDIS_HEALTH_USERNAME": USER,
    "REDIS_HEALTH_HOST": "redis",
    "REDIS_HEALTH_PORT": "6379",
    "REDIS_HEALTH_DB": "0",
    "REDIS_HEALTH_SCHEME": "redis",
    "REDIS_HEALTH_PASSWORD_FILE": SECRET_PATH,
}


class RedisHealthIdentityTests(SimpleTestCase):

    def setUp(self):
        super().setUp()

        reader = patch(
            "core.health._read_health_password",
            return_value=PASSWORD,
        )

        self.reader = reader.start()
        self.addCleanup(reader.stop)

    def test_dedicated_identity_is_accepted(self):
        with patch.dict(os.environ, HEALTH_ENV, clear=True):
            options = _health_redis_options()

        self.assertEqual(
            options,
            {
                "host": "redis",
                "port": 6379,
                "db": 0,
                "username": USER,
                "password": PASSWORD,
                "ssl": False,
            },
        )

        self.reader.assert_called_once_with(SECRET_PATH)

    def test_missing_identity_is_rejected(self):
        environment = dict(HEALTH_ENV)
        del environment["REDIS_HEALTH_USERNAME"]

        with patch.dict(os.environ, environment, clear=True):
            with self.assertRaises(ValueError):
                _health_redis_options()

        self.reader.assert_not_called()

    def test_missing_connection_settings_are_rejected(self):
        for key in HEALTH_ENV:
            if key == "REDIS_HEALTH_USERNAME":
                continue

            with self.subTest(key=key):
                self.reader.reset_mock()

                environment = dict(HEALTH_ENV)
                del environment[key]

                with patch.dict(os.environ, environment, clear=True):
                    with self.assertRaises(ValueError):
                        _health_redis_options()

                self.reader.assert_not_called()

    def test_invalid_credentials_are_rejected(self):
        invalid_users = (
            "",
            "default",
            "DEFAULT",
            "_invalid",
            "invalid user",
            "invalid:user",
            "invalid@user",
            "invalid/user",
            "a" * 81,
            "invalid\nuser",
        )

        for index, username in enumerate(invalid_users):
            with self.subTest(case=index):
                self.reader.reset_mock()

                environment = {
                    **HEALTH_ENV,
                    "REDIS_HEALTH_USERNAME": username,
                }

                with patch.dict(os.environ, environment, clear=True):
                    with self.assertRaises(ValueError):
                        _health_redis_options()

                self.reader.assert_not_called()

    def test_legacy_url_is_never_used(self):
        operational = {
            "REDIS_URL": "redis://legacy:6379/0",
            "CHANNEL_LAYER_REDIS_URL": "redis://channels:6379/0",
        }

        with self.subTest(case="operational_only"):
            with patch.dict(os.environ, operational, clear=True):
                with self.assertRaises(ValueError):
                    _health_redis_options()

            self.reader.assert_not_called()

        with self.subTest(case="dedicated_and_operational"):
            environment = {**HEALTH_ENV, **operational}

            with patch.dict(os.environ, environment, clear=True):
                options = _health_redis_options()

            self.assertEqual(options["host"], "redis")
            self.assertEqual(options["username"], USER)
            self.assertEqual(options["password"], PASSWORD)
            self.reader.assert_called_once_with(SECRET_PATH)

    def test_invalid_connection_parameters_are_rejected(self):
        cases = {
            "REDIS_HEALTH_HOST": (
                "",
                "redis:6379",
                "redis/path",
                "redis?socket_timeout=99",
                "redis@other",
                "redis host",
                "-redis",
                "redis-",
                "redis..internal",
                "999.999.999.999",
                "fe80::1%eth0",
                "a" * 254,
            ),
            "REDIS_HEALTH_PORT": (
                "",
                "0",
                "65536",
                "-1",
                "+6379",
                "6379.0",
                "6379 ",
                "999999",
            ),
            "REDIS_HEALTH_DB": (
                "",
                "1",
                "-1",
                "00",
                "0 ",
            ),
            "REDIS_HEALTH_SCHEME": (
                "",
                "http",
                "REDIS",
                "rediss://",
            ),
            "REDIS_HEALTH_PASSWORD_FILE": (
                "",
                "/tmp/health-password",
                SECRET_PATH + "/../other",
            ),
        }

        for key, values in cases.items():
            for index, value in enumerate(values):
                with self.subTest(key=key, case=index):
                    self.reader.reset_mock()

                    environment = {
                        **HEALTH_ENV,
                        key: value,
                    }

                    with patch.dict(os.environ, environment, clear=True):
                        with self.assertRaises(ValueError):
                            _health_redis_options()

                    self.reader.assert_not_called()

        # Positive controls for valid address representations.
        for host in ("redis", "redis.internal", "127.0.0.1", "::1"):
            with self.subTest(valid_host=host):
                with patch.dict(
                    os.environ,
                    {**HEALTH_ENV, "REDIS_HEALTH_HOST": host},
                    clear=True,
                ):
                    self.assertEqual(
                        _health_redis_options()["host"],
                        host,
                    )

    def test_tls_configuration_is_strict(self):
        with patch.dict(os.environ, HEALTH_ENV, clear=True):
            plain = _health_redis_options()

        self.assertIs(plain["ssl"], False)
        self.assertNotIn("ssl_cert_reqs", plain)
        self.assertNotIn("ssl_check_hostname", plain)

        with patch.dict(
            os.environ,
            {**HEALTH_ENV, "REDIS_HEALTH_SCHEME": "rediss"},
            clear=True,
        ):
            tls = _health_redis_options()

        self.assertIs(tls["ssl"], True)
        self.assertEqual(tls["ssl_cert_reqs"], "required")
        self.assertIs(tls["ssl_check_hostname"], True)

        self.assertEqual(tls["username"], USER)
        self.assertEqual(tls["password"], PASSWORD)

    def test_legacy_health_configuration_is_rejected(self):
        for key in ("REDIS_HEALTH_URL", "REDIS_HEALTH_PASSWORD"):
            for value in ("", "synthetic-legacy-value"):
                with self.subTest(key=key, empty=not value):
                    self.reader.reset_mock()

                    with patch.dict(
                        os.environ,
                        {**HEALTH_ENV, key: value},
                        clear=True,
                    ):
                        with self.assertRaises(ValueError):
                            _health_redis_options()

                    self.reader.assert_not_called()


class PostgresHealthProbeTests(SimpleTestCase):

    def configure_probe(self, connection):

        probe = connection.copy.return_value

        probe.settings_dict = {
            "CONN_MAX_AGE": 60,
            "CONN_HEALTH_CHECKS": True,
            "AUTOCOMMIT": False,
            "OPTIONS": {
                "pool": True,
                "options": "-c application_name=synthetic",
            },
        }

        cursor = (
            probe.cursor.return_value
            .__enter__.return_value
        )

        return probe, cursor

    @patch("core.health.connection")
    def test_active_query_and_cleanup(self, connection):

        probe, cursor = self.configure_probe(connection)
        cursor.fetchone.return_value = (1,)

        _check_postgres()

        connection.copy.assert_called_once()
        cursor.execute.assert_called_once_with("SELECT 1")
        probe.close.assert_called_once()

        config = probe.settings_dict
        options = config["OPTIONS"]

        self.assertEqual(config["CONN_MAX_AGE"], 0)
        self.assertFalse(config["CONN_HEALTH_CHECKS"])
        self.assertTrue(config["AUTOCOMMIT"])

        self.assertEqual(options["connect_timeout"], 2)
        self.assertEqual(options["tcp_user_timeout"], 1500)

        self.assertIn(
            "statement_timeout=1000", options["options"]
        )

        self.assertIn(
            "application_name=synthetic", options["options"]
        )

        self.assertNotIn("pool", options)

    @patch("core.health.connection")
    def test_unexpected_query_response(self, connection):

        probe, cursor = self.configure_probe(connection)
        cursor.fetchone.return_value = (0,)

        with self.assertRaises(RuntimeError):
            _check_postgres()

        probe.close.assert_called_once()

    @patch("core.health.connection")
    def test_connection_failure_closes_probe(self, connection):

        probe, cursor = self.configure_probe(connection)

        probe.cursor.side_effect = RuntimeError("synthetic")

        with self.assertRaises(RuntimeError):
            _check_postgres()

        probe.close.assert_called_once()

    @patch("core.health.connection")
    def test_query_failure_closes_probe(self, connection):

        probe, cursor = self.configure_probe(connection)

        cursor.execute.side_effect = RuntimeError("synthetic")

        with self.assertRaises(RuntimeError):
            _check_postgres()

        probe.close.assert_called_once()


class BackendHealthResponseTests(SimpleTestCase):

    def setUp(self):
        super().setUp()

        reader = patch(
            "core.health._read_health_password",
            return_value=PASSWORD,
        )

        self.reader = reader.start()
        self.addCleanup(reader.stop)

    @patch("core.health.redis.Redis")
    @patch("core.health._check_postgres")
    def test_strict_ping_response(self, postgres, factory):
        cases = (
            (True, 200),
            (False, 503),
            (None, 503),
            (1, 503),
            ("PONG", 503),
            (b"PONG", 503),
            (MagicMock(), 503),
        )

        with patch.dict(os.environ, HEALTH_ENV, clear=True):
            for index, (value, status) in enumerate(cases):
                with self.subTest(case=index):
                    factory.reset_mock()

                    context = factory.return_value
                    client = context.__enter__.return_value
                    client.ping.return_value = value

                    response = health_check(None)
                    body = json.loads(response.content)

                    self.assertEqual(response.status_code, status)

                    self.assertEqual(
                        body,
                        {
                            "status": "ok" if status == 200 else "degraded",
                            "services": {
                                "django": "ok",
                                "postgres": "ok",
                                "redis": "ok" if status == 200 else "error",
                            },
                        },
                    )

                    factory.assert_called_once()
                    client.ping.assert_called_once()
                    context.__exit__.assert_called_once()

    @patch("core.health.redis.Redis")
    @patch("core.health._check_postgres")
    def test_invalid_identity_never_creates_client(self, postgres, factory):
        invalid_environments = (
            {**HEALTH_ENV, "REDIS_HEALTH_USERNAME": "default"},
            {**HEALTH_ENV, "REDIS_HEALTH_USERNAME": ""},
            {**HEALTH_ENV, "REDIS_HEALTH_URL": ""},
        )

        for index, environment in enumerate(invalid_environments):
            with self.subTest(case=index):
                factory.reset_mock()
                self.reader.reset_mock()

                with patch.dict(os.environ, environment, clear=True):
                    response = health_check(None)

                self.assertEqual(response.status_code, 503)
                factory.assert_not_called()
                self.reader.assert_not_called()

        # Invalid or missing secret must also fail before
        # constructing the Redis client.
        with self.subTest(case="private_file_error"):
            factory.reset_mock()

            self.reader.side_effect = ValueError(
                "SYNTHETIC_PRIVATE_FILE_ERROR"
            )

            with patch.dict(os.environ, HEALTH_ENV, clear=True):
                response = health_check(None)

            self.assertEqual(response.status_code, 503)
            self.assertEqual(
                json.loads(response.content)["services"]["redis"],
                "error",
            )

            self.assertNotIn(
                "SYNTHETIC_PRIVATE_FILE_ERROR",
                response.content.decode(),
            )

            factory.assert_not_called()

    @patch("core.health.redis.Redis")
    @patch("core.health._check_postgres")
    def test_postgres_failure_is_degraded(self, postgres, factory):
        postgres.side_effect = RuntimeError("synthetic")

        context = factory.return_value
        client = context.__enter__.return_value
        client.ping.return_value = True

        with patch.dict(os.environ, HEALTH_ENV, clear=True):
            response = health_check(None)

        self.assertEqual(response.status_code, 503)

        self.assertEqual(
            json.loads(response.content),
            {
                "status": "degraded",
                "services": {
                    "django": "ok",
                    "postgres": "error",
                    "redis": "ok",
                },
            },
        )

        context.__exit__.assert_called_once()

    @patch("core.health.redis.Redis")
    @patch("core.health._check_postgres")
    def test_exceptions_do_not_disclose_details(self, postgres, factory):
        marker = "SYNTHETIC_PRIVATE_ERROR"

        private_error = (
            marker + ":" + PASSWORD + ":" + SECRET_PATH
        )

        context = factory.return_value
        client = context.__enter__.return_value
        context.__exit__.return_value = False

        with patch.dict(os.environ, HEALTH_ENV, clear=True):

            with self.subTest(case="dependency_errors"):
                postgres.side_effect = RuntimeError(private_error)
                client.ping.side_effect = RuntimeError(private_error)

                response = health_check(None)

                self.assertEqual(response.status_code, 503)

                self.assertEqual(
                    json.loads(response.content),
                    {
                        "status": "degraded",
                        "services": {
                            "django": "ok",
                            "postgres": "error",
                            "redis": "error",
                        },
                    },
                )

                for secret in (marker, PASSWORD, SECRET_PATH):
                    self.assertNotIn(secret, response.content.decode())

                context.__exit__.assert_called_once()

            with self.subTest(case="redis_cleanup_error"):
                context.reset_mock()

                postgres.side_effect = None
                client.ping.side_effect = None
                client.ping.return_value = True

                context.__exit__.side_effect = RuntimeError(
                    private_error
                )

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

                for secret in (marker, PASSWORD, SECRET_PATH):
                    self.assertNotIn(secret, response.content.decode())

                context.__exit__.assert_called_once()

            with self.subTest(case="constructor_error"):
                factory.reset_mock()

                factory.side_effect = RuntimeError(private_error)

                response = health_check(None)

                self.assertEqual(response.status_code, 503)

                self.assertEqual(
                    json.loads(response.content)["services"]["redis"],
                    "error",
                )

                for secret in (marker, PASSWORD, SECRET_PATH):
                    self.assertNotIn(secret, response.content.decode())

                context.__enter__.assert_not_called()


class RedisHealthPasswordFileTests(SimpleTestCase):

    def setUp(self):
        super().setUp()

        directory = tempfile.TemporaryDirectory(
            prefix="heykids-health-unit-",
        )

        self.addCleanup(directory.cleanup)

        self.root = Path(directory.name)
        self.path = self.root / "health-password"

    def write_secret(self, content, mode=0o400):
        if self.path.exists():
            self.path.chmod(0o600)
            self.path.unlink()

        self.path.write_bytes(content)
        self.path.chmod(mode)

    def test_valid_password_file_formats(self):
        for value in (
            PASSWORD.encode(),
            PASSWORD.encode() + b"\n",
            PASSWORD.upper().encode() + b"\n",
        ):
            with self.subTest(length=len(value)):
                self.write_secret(value)

                expected = value[:64].decode("ascii")

                self.assertEqual(
                    _read_health_password(str(self.path)),
                    expected,
                )

    def test_invalid_password_file_contents(self):
        cases = (
            b"",
            b"a" * 63,
            b"a" * 65,
            b"a" * 66,
            b"a" * 4096,
            b"z" + b"a" * 63,
            b"a" * 64 + b"\r\n",
            b"a" * 64 + b"\n\n",
            b" " + b"a" * 63,
            b"a" * 63 + b" ",
            b"a" * 63 + b"\x00",
            b"a" * 63 + b"\xff",
        )

        for index, value in enumerate(cases):
            with self.subTest(case=index):
                self.write_secret(value)

                with self.assertRaises(ValueError):
                    _read_health_password(str(self.path))

    def test_special_file_types_are_rejected(self):
        self.write_secret(PASSWORD.encode())

        directory = self.root / "directory"
        directory.mkdir()

        symlink = self.root / "symlink"
        symlink.symlink_to(self.path)

        fifo = self.root / "fifo"
        os.mkfifo(fifo, 0o400)

        for kind, path in (
            ("directory", directory),
            ("symlink", symlink),
            ("fifo", fifo),
        ):
            with self.subTest(kind=kind):
                with self.assertRaises(ValueError):
                    _read_health_password(str(path))

    def test_missing_or_inaccessible_file_is_rejected(self):
        with self.assertRaises(ValueError):
            _read_health_password(str(self.path))

        self.write_secret(PASSWORD.encode())

        with patch(
            "core.health.os.open",
            side_effect=PermissionError("synthetic"),
        ):
            with self.assertRaises(ValueError):
                _read_health_password(str(self.path))

    def test_private_mode_is_required(self):
        for mode in (
            0o000,
            0o200,
            0o440,
            0o444,
            0o600,
            0o640,
            0o644,
            0o700,
        ):
            with self.subTest(mode=oct(mode)):
                self.write_secret(PASSWORD.encode(), mode=mode)

                with self.assertRaises(ValueError):
                    _read_health_password(str(self.path))

        self.write_secret(PASSWORD.encode(), mode=0o400)

        self.assertEqual(
            _read_health_password(str(self.path)),
            PASSWORD,
        )

    def test_wrong_owner_is_rejected(self):
        self.write_secret(PASSWORD.encode())

        actual_uid = self.path.stat().st_uid

        # Simulated UID mismatch without privileged chown.
        with patch(
            "core.health.os.geteuid",
            return_value=actual_uid + 1,
        ):
            with self.assertRaises(ValueError):
                _read_health_password(str(self.path))

        self.assertEqual(
            _read_health_password(str(self.path)),
            PASSWORD,
        )

    def test_partial_reads_and_successful_close(self):
        self.write_secret(PASSWORD.encode() + b"\n")

        real_read = os.read
        real_close = os.close

        def partial_read(fd, size):
            return real_read(fd, min(size, 7))

        with patch(
            "core.health.os.read",
            side_effect=partial_read,
        ) as reader:
            with patch(
                "core.health.os.close",
                wraps=real_close,
            ) as closer:

                value = _read_health_password(str(self.path))

        self.assertEqual(value, PASSWORD)
        self.assertGreater(reader.call_count, 1)
        closer.assert_called_once()

        requests = [
            call.args[1]
            for call in reader.call_args_list
        ]

        self.assertTrue(
            all(0 < size <= 66 for size in requests)
        )

        self.assertEqual(requests[0], 66)

        self.assertTrue(
            all(
                later < earlier
                for earlier, later in zip(requests, requests[1:])
            )
        )

    def test_read_budget_is_bounded(self):
        self.write_secret(PASSWORD.encode())

        # Simulate a file returning more data than its
        # initial fstat size, without modifying real files.
        with patch(
            "core.health.os.read",
            return_value=b"a" * 66,
        ) as reader:
            with self.assertRaises(ValueError):
                _read_health_password(str(self.path))

        reader.assert_called_once()

        self.assertEqual(reader.call_args.args[1], 66)

    def test_descriptor_closed_after_read_failure(self):
        self.write_secret(PASSWORD.encode())

        real_close = os.close

        with patch(
            "core.health.os.read",
            side_effect=OSError("synthetic read failure"),
        ):
            with patch(
                "core.health.os.close",
                wraps=real_close,
            ) as closer:
                with self.assertRaises(ValueError):
                    _read_health_password(str(self.path))

        closer.assert_called_once()

    def test_metadata_change_during_read_is_rejected(self):
        self.write_secret(PASSWORD.encode())

        original = self.path.stat()

        fields = (
            "st_dev", "st_ino", "st_mode",
            "st_uid", "st_gid", "st_size",
            "st_mtime_ns", "st_ctime_ns",
        )

        changed = SimpleNamespace(
            **{
                field: getattr(original, field)
                for field in fields
            }
        )

        changed.st_mtime_ns += 1

        real_close = os.close

        with patch(
            "core.health.os.fstat",
            side_effect=[original, changed],
        ) as metadata:
            with patch(
                "core.health.os.close",
                wraps=real_close,
            ) as closer:
                with self.assertRaises(ValueError):
                    _read_health_password(str(self.path))

        self.assertEqual(metadata.call_count, 2)
        closer.assert_called_once()
