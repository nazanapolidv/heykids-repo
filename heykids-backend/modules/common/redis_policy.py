"""Shared Redis connection policy for HeyKids!."""

import re

from urllib.parse import urlsplit

from redis.backoff import NoBackoff
from redis.exceptions import RedisError
from redis.retry import Retry
from redis.asyncio.retry import Retry as AsyncRetry

from redis.maint_notifications import (
    MaintNotificationsConfig,
)


REDIS_CONNECT_TIMEOUT = 1
REDIS_SYNC_SOCKET_TIMEOUT = 1
REDIS_CHANNELS_SOCKET_TIMEOUT = 10

REDIS_HEALTH_MAX_CONNECTIONS = 1
REDIS_SYNC_MAX_CONNECTIONS = 16
REDIS_CHANNELS_MAX_CONNECTIONS = 64

REDIS_COMMAND_RETRIES = 0


class InvalidRedisURL(RedisError):
    """A Redis URL violates the application connection policy."""


def validate_redis_url(url):
    """Reject URL options that could override connection policy."""

    error_message = "Invalid Redis connection URL."

    if not isinstance(url, str) or not url:
        raise InvalidRedisURL(error_message)

    if (
        "?" in url
        or "#" in url
        or any(character.isspace() for character in url)
        or any(ord(character) < 32 for character in url)
        or "\x7f" in url
    ):
        raise InvalidRedisURL(error_message)

    try:
        parsed = urlsplit(url)

        if parsed.scheme not in {"redis", "rediss"}:
            raise InvalidRedisURL(error_message)

        if not parsed.hostname:
            raise InvalidRedisURL(error_message)

        port = parsed.port

        if port is not None and not 1 <= port <= 65535:
            raise InvalidRedisURL(error_message)

        if (
            parsed.path not in {"", "/"}
            and re.fullmatch(r"/[0-9]+", parsed.path) is None
        ):
            raise InvalidRedisURL(error_message)

        if parsed.query or parsed.fragment:
            raise InvalidRedisURL(error_message)

    except ValueError:
        raise InvalidRedisURL(error_message) from None

    return url


def sync_redis_options(*, health=False):
    """Return fresh options for an independent synchronous client."""

    return {
        "socket_connect_timeout": REDIS_CONNECT_TIMEOUT,
        "socket_timeout": REDIS_SYNC_SOCKET_TIMEOUT,
        "socket_keepalive": True,
        "health_check_interval": 0,

        "max_connections": (
            REDIS_HEALTH_MAX_CONNECTIONS
            if health
            else REDIS_SYNC_MAX_CONNECTIONS
        ),

        "decode_responses": not health,

        "retry": Retry(
            NoBackoff(),
            REDIS_COMMAND_RETRIES,
        ),

        "maint_notifications_config": (
            MaintNotificationsConfig(enabled=False)
        ),
    }


def channels_redis_host(url):
    """Return connection options for a Channels asyncio pool."""

    return {
        "address": validate_redis_url(url),

        "socket_connect_timeout": REDIS_CONNECT_TIMEOUT,

        # Keep a margin over Channels' 5-second blocking receive.
        "socket_timeout": REDIS_CHANNELS_SOCKET_TIMEOUT,

        "socket_keepalive": True,
        "health_check_interval": 0,

        "max_connections": REDIS_CHANNELS_MAX_CONNECTIONS,

        "decode_responses": False,

        "retry": AsyncRetry(
            NoBackoff(),
            REDIS_COMMAND_RETRIES,
        ),

        "maint_notifications_config": (
            MaintNotificationsConfig(enabled=False)
        ),
    }
