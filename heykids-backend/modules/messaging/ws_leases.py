"""
Leases efímeros para conexiones WebSocket de Messaging.

Propiedades:
- Redis DB1.
- Redis TIME como reloj autoritativo.
- admisión atómica CHILD + network origin.
- identidades pseudonimizadas mediante HMAC-SHA256.
- TTL en lugar de INCR/DECR para tolerar crashes.
- renovación atómica sin recrear leases faltantes.
"""

import hashlib
import hmac
import ipaddress
import secrets
from dataclasses import dataclass
from functools import lru_cache
from uuid import UUID

from django.conf import settings

from redis import Redis
from modules.common.redis_policy import (
    sync_redis_options,
    validate_redis_url,
)
from redis.exceptions import RedisError


WS_LEASE_KEY_PREFIX = (
    "heykids:messaging:ws-lease:v1"
)

WS_LEASE_TTL_MS = 90_000
WS_LEASE_USER_LIMIT = 5
WS_LEASE_ORIGIN_LIMIT = 100

WS_LEASE_CONNECTION_BYTES = 24


_ADMIT_LEASE_LUA = """#!lua

local current = redis.call('TIME')
local now = current[1] * 1000
    + math.floor(current[2] / 1000)

local ttl_ms = tonumber(ARGV[1])
local user_limit = tonumber(ARGV[2])
local origin_limit = tonumber(ARGV[3])
local connection_id = ARGV[4]

redis.call(
    'ZREMRANGEBYSCORE',
    KEYS[1],
    '-inf',
    now
)

redis.call(
    'ZREMRANGEBYSCORE',
    KEYS[2],
    '-inf',
    now
)

local user_count = redis.call(
    'ZCARD',
    KEYS[1]
)

local origin_count = redis.call(
    'ZCARD',
    KEYS[2]
)

if user_count >= user_limit
    or origin_count >= origin_limit
then
    if user_count == 0 then
        redis.call('DEL', KEYS[1])
    end

    if origin_count == 0 then
        redis.call('DEL', KEYS[2])
    end

    return {
        0,
        now,
        user_count,
        origin_count
    }
end

local expires_at = now + ttl_ms

redis.call(
    'ZADD',
    KEYS[1],
    expires_at,
    connection_id
)

redis.call(
    'ZADD',
    KEYS[2],
    expires_at,
    connection_id
)

redis.call(
    'PEXPIREAT',
    KEYS[1],
    expires_at
)

redis.call(
    'PEXPIREAT',
    KEYS[2],
    expires_at
)

return {
    1,
    expires_at,
    user_count + 1,
    origin_count + 1
}
"""


_RENEW_LEASE_LUA = """#!lua

local current = redis.call('TIME')
local now = current[1] * 1000
    + math.floor(current[2] / 1000)

local ttl_ms = tonumber(ARGV[1])
local connection_id = ARGV[2]

redis.call(
    'ZREMRANGEBYSCORE',
    KEYS[1],
    '-inf',
    now
)

redis.call(
    'ZREMRANGEBYSCORE',
    KEYS[2],
    '-inf',
    now
)

local user_score = redis.call(
    'ZSCORE',
    KEYS[1],
    connection_id
)

local origin_score = redis.call(
    'ZSCORE',
    KEYS[2],
    connection_id
)

if not user_score or not origin_score then
    -- Un lease parcial tampoco se repara.
    -- Eliminamos cualquier mitad sobreviviente.
    redis.call(
        'ZREM',
        KEYS[1],
        connection_id
    )

    redis.call(
        'ZREM',
        KEYS[2],
        connection_id
    )

    if redis.call('ZCARD', KEYS[1]) == 0 then
        redis.call('DEL', KEYS[1])
    end

    if redis.call('ZCARD', KEYS[2]) == 0 then
        redis.call('DEL', KEYS[2])
    end

    return {0, now}
end

local expires_at = now + ttl_ms

redis.call(
    'ZADD',
    KEYS[1],
    'XX',
    expires_at,
    connection_id
)

redis.call(
    'ZADD',
    KEYS[2],
    'XX',
    expires_at,
    connection_id
)

redis.call(
    'PEXPIREAT',
    KEYS[1],
    expires_at
)

redis.call(
    'PEXPIREAT',
    KEYS[2],
    expires_at
)

return {1, expires_at}
"""


_RELEASE_LEASE_LUA = """
local connection_id = ARGV[1]

local removed_user = redis.call(
    'ZREM',
    KEYS[1],
    connection_id
)

local removed_origin = redis.call(
    'ZREM',
    KEYS[2],
    connection_id
)

if redis.call('ZCARD', KEYS[1]) == 0 then
    redis.call('DEL', KEYS[1])
end

if redis.call('ZCARD', KEYS[2]) == 0 then
    redis.call('DEL', KEYS[2])
end

return {
    removed_user,
    removed_origin
}
"""


class WSLeaseError(Exception):
    pass


class WSLeaseUnavailableError(
    WSLeaseError
):
    pass


@dataclass(frozen=True)
class WSConnectionLease:
    """
    Handle exclusivamente interno.

    Las Redis keys sólo contienen identidades
    pseudonimizadas.
    """

    connection_id: str
    user_key: str
    origin_key: str


@lru_cache(maxsize=4)
def _redis_client(url):
    return Redis.from_url(
        validate_redis_url(url),
        **sync_redis_options(),
    )


def _identity_digest(
    *,
    kind,
    value,
):
    message = (
        "messaging-ws-lease:v1:"
        f"{kind}:{value}"
    )

    return hmac.new(
        settings.SECRET_KEY.encode(
            "utf-8"
        ),
        message.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()


def _lease_keys(
    *,
    user_id,
    origin,
):
    try:
        normalized_user = str(
            UUID(str(user_id))
        )
        normalized_origin = str(
            ipaddress.ip_address(origin)
        )
    except (
        TypeError,
        ValueError,
        AttributeError,
    ):
        raise WSLeaseUnavailableError(
            "Identidad WebSocket inválida."
        ) from None

    user_digest = _identity_digest(
        kind="user",
        value=normalized_user,
    )
    origin_digest = _identity_digest(
        kind="origin",
        value=normalized_origin,
    )

    return (
        (
            f"{WS_LEASE_KEY_PREFIX}:"
            f"user:{user_digest}"
        ),
        (
            f"{WS_LEASE_KEY_PREFIX}:"
            f"origin:{origin_digest}"
        ),
    )


def _validate_runtime_configuration():
    values = (
        WS_LEASE_TTL_MS,
        WS_LEASE_USER_LIMIT,
        WS_LEASE_ORIGIN_LIMIT,
        WS_LEASE_CONNECTION_BYTES,
    )

    if any(
        not isinstance(value, int)
        or isinstance(value, bool)
        or value <= 0
        for value in values
    ):
        raise WSLeaseUnavailableError(
            "Configuración WebSocket inválida."
        )


def admit_ws_connection(
    *,
    user_id,
    origin,
):
    """
    Intenta adquirir un lease.

    Retorna:
        WSConnectionLease -> admitido
        None              -> capacidad agotada

    Redis/config inválidos:
        WSLeaseUnavailableError
    """

    _validate_runtime_configuration()

    user_key, origin_key = _lease_keys(
        user_id=user_id,
        origin=origin,
    )

    connection_id = secrets.token_urlsafe(
        WS_LEASE_CONNECTION_BYTES
    )

    try:
        result = _redis_client(
            settings.MESSAGING_WS_REDIS_URL
        ).eval(
            _ADMIT_LEASE_LUA,
            2,
            user_key,
            origin_key,
            WS_LEASE_TTL_MS,
            WS_LEASE_USER_LIMIT,
            WS_LEASE_ORIGIN_LIMIT,
            connection_id,
        )
    except RedisError as exc:
        raise WSLeaseUnavailableError(
            "Estado WebSocket no disponible."
        ) from exc

    if (
        not isinstance(
            result,
            (list, tuple),
        )
        or len(result) != 4
    ):
        raise WSLeaseUnavailableError(
            "Respuesta Redis inválida."
        )

    try:
        admitted = int(result[0])
    except (TypeError, ValueError):
        raise WSLeaseUnavailableError(
            "Respuesta Redis inválida."
        ) from None

    if admitted == 0:
        return None

    if admitted != 1:
        raise WSLeaseUnavailableError(
            "Respuesta Redis inválida."
        )

    return WSConnectionLease(
        connection_id=connection_id,
        user_key=user_key,
        origin_key=origin_key,
    )


def renew_ws_connection(
    *,
    lease,
):
    """
    Renueva un lease existente.

    Si falta una o ambas mitades:
        False

    Nunca recrea un lease perdido.
    """

    if not isinstance(
        lease,
        WSConnectionLease,
    ):
        raise WSLeaseUnavailableError(
            "Lease WebSocket inválido."
        )

    _validate_runtime_configuration()

    try:
        result = _redis_client(
            settings.MESSAGING_WS_REDIS_URL
        ).eval(
            _RENEW_LEASE_LUA,
            2,
            lease.user_key,
            lease.origin_key,
            WS_LEASE_TTL_MS,
            lease.connection_id,
        )
    except RedisError as exc:
        raise WSLeaseUnavailableError(
            "Estado WebSocket no disponible."
        ) from exc

    if (
        not isinstance(
            result,
            (list, tuple),
        )
        or len(result) != 2
    ):
        raise WSLeaseUnavailableError(
            "Respuesta Redis inválida."
        )

    try:
        renewed = int(result[0])
    except (TypeError, ValueError):
        raise WSLeaseUnavailableError(
            "Respuesta Redis inválida."
        ) from None

    if renewed == 1:
        return True

    if renewed == 0:
        return False

    raise WSLeaseUnavailableError(
        "Respuesta Redis inválida."
    )


def release_ws_connection(
    *,
    lease,
):
    """
    Libera ambas mitades del lease.

    El Consumer invocará esta operación best-effort
    durante disconnect.
    """

    if not isinstance(
        lease,
        WSConnectionLease,
    ):
        raise WSLeaseUnavailableError(
            "Lease WebSocket inválido."
        )

    try:
        result = _redis_client(
            settings.MESSAGING_WS_REDIS_URL
        ).eval(
            _RELEASE_LEASE_LUA,
            2,
            lease.user_key,
            lease.origin_key,
            lease.connection_id,
        )
    except RedisError as exc:
        raise WSLeaseUnavailableError(
            "Estado WebSocket no disponible."
        ) from exc

    if (
        not isinstance(
            result,
            (list, tuple),
        )
        or len(result) != 2
    ):
        raise WSLeaseUnavailableError(
            "Respuesta Redis inválida."
        )
