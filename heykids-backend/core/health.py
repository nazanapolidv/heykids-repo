import re


import os

import redis
from modules.common.redis_policy import sync_redis_options
from django.db import connection
from django.http import JsonResponse


import stat
import ipaddress


def _read_health_password(path):
    """Read a bounded, private Redis health credential."""

    fd = None

    try:
        fd = os.open(
            path,
            os.O_RDONLY
            | os.O_NOFOLLOW
            | os.O_CLOEXEC
            | os.O_NONBLOCK,
        )

        before = os.fstat(fd)

        if (
            not stat.S_ISREG(before.st_mode)
            or stat.S_IMODE(before.st_mode) != 0o400
            or before.st_uid != os.geteuid()
            or before.st_size not in (64, 65)
        ):
            raise ValueError("Invalid Redis health configuration")

        data = bytearray()

        while len(data) < 66:
            chunk = os.read(fd, 66 - len(data))

            if not chunk:
                break

            data.extend(chunk)

        after = os.fstat(fd)

        metadata_fields = (
            "st_dev", "st_ino", "st_mode",
            "st_uid", "st_gid", "st_size",
            "st_mtime_ns", "st_ctime_ns",
        )

        if any(
            getattr(before, field) != getattr(after, field)
            for field in metadata_fields
        ):
            raise ValueError("Invalid Redis health configuration")

        if len(data) != before.st_size:
            raise ValueError("Invalid Redis health configuration")

        if not re.fullmatch(
            rb"[0-9a-fA-F]{64}\n?",
            bytes(data),
        ):
            raise ValueError("Invalid Redis health configuration")

        return bytes(data[:64]).decode("ascii")

    except OSError:
        raise ValueError(
            "Invalid Redis health configuration"
        ) from None

    finally:
        if fd is not None:
            os.close(fd)


def _validate_health_host(host):
    if not host or len(host) > 253 or not host.isascii():
        raise ValueError("Invalid Redis health configuration")

    if "%" in host:
        raise ValueError("Invalid Redis health configuration")

    try:
        ipaddress.ip_address(host)
        return host

    except ValueError:
        pass

    if all(character in "0123456789." for character in host):
        raise ValueError("Invalid Redis health configuration")

    labels = host.split(".")

    if not all(
        re.fullmatch(
            r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?",
            label,
        )
        for label in labels
    ):
        raise ValueError("Invalid Redis health configuration")

    return host


def _health_redis_options():
    """Build health-only connection parameters without a URL."""

    if any(
        name in os.environ
        for name in (
            "REDIS_HEALTH_URL",
            "REDIS_HEALTH_PASSWORD",
        )
    ):
        raise ValueError("Invalid Redis health configuration")

    try:
        username = os.environ["REDIS_HEALTH_USERNAME"]
        host = os.environ["REDIS_HEALTH_HOST"]
        port = os.environ["REDIS_HEALTH_PORT"]
        db = os.environ["REDIS_HEALTH_DB"]
        scheme = os.environ["REDIS_HEALTH_SCHEME"]
        path = os.environ["REDIS_HEALTH_PASSWORD_FILE"]

    except KeyError:
        raise ValueError(
            "Invalid Redis health configuration"
        ) from None

    if (
        not re.fullmatch(
            r"[A-Za-z0-9][A-Za-z0-9_.-]{0,79}",
            username,
        )
        or username.lower() == "default"
    ):
        raise ValueError("Invalid Redis health configuration")

    if not re.fullmatch(r"[0-9]{1,5}", port):
        raise ValueError("Invalid Redis health configuration")

    port = int(port)

    if not 1 <= port <= 65535:
        raise ValueError("Invalid Redis health configuration")

    # Nonzero databases require SELECT, which the health ACL
    # deliberately does not grant.

    if db != "0":
        raise ValueError("Invalid Redis health configuration")

    if scheme not in ("redis", "rediss"):
        raise ValueError("Invalid Redis health configuration")

    if path != "/run/secrets/redis-health-password":
        raise ValueError("Invalid Redis health configuration")

    host = _validate_health_host(host)

    options = {
        "host": host,
        "port": port,
        "db": 0,
        "username": username,
        "password": _read_health_password(path),
        "ssl": scheme == "rediss",
    }

    if scheme == "rediss":
        options.update(
            ssl_cert_reqs="required",
            ssl_check_hostname=True,
        )

    return options


def _check_postgres():
    """Perform an active query on an isolated connection."""

    probe = connection.copy()

    try:
        config = probe.settings_dict

        config["CONN_MAX_AGE"] = 0
        config["CONN_HEALTH_CHECKS"] = False
        config["AUTOCOMMIT"] = True

        options = dict(config.get("OPTIONS") or {})
        config["OPTIONS"] = options

        options.pop("pool", None)

        options["connect_timeout"] = 2
        options["tcp_user_timeout"] = 1500

        existing = options.get("options", "")

        options["options"] = (
            existing + " -c statement_timeout=1000"
        ).strip()

        with probe.cursor() as cursor:
            cursor.execute("SELECT 1")

            if cursor.fetchone() != (1,):
                raise RuntimeError(
                    "Unexpected PostgreSQL health response"
                )

    finally:
        probe.close()


def health_check(request):
    services = {'django': 'ok', 'postgres': 'error', 'redis': 'error'}
    try:
        _check_postgres()
        services['postgres'] = 'ok'
    except Exception:
        pass
    try:
        with redis.Redis(**_health_redis_options(), **sync_redis_options(health=True)) as redis_client:
            if redis_client.ping() is True:
                services['redis'] = 'ok'
    except Exception:
        services['redis'] = 'error'
    is_healthy = all((status == 'ok' for status in services.values()))
    return JsonResponse({'status': 'ok' if is_healthy else 'degraded', 'services': services}, status=200 if is_healthy else 503)
