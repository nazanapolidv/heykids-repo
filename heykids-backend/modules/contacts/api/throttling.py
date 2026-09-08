"""
Rate limiting compartido de Contacts.

Redis ejecuta una única operación Lua para comprobar y consumir
todas las cuotas. No se utiliza caché local como fallback.
"""

import hashlib
import hmac
import ipaddress
import math
from functools import lru_cache
from uuid import UUID

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured

from redis import Redis
from redis.exceptions import RedisError

from rest_framework.exceptions import (
    APIException,
    NotAuthenticated,
    Throttled,
)
from rest_framework.throttling import BaseThrottle


class ContactRateLimitUnavailable(APIException):
    status_code = 503
    default_detail = "No se pudo completar la operación."
    default_code = "rate_limit_unavailable"


# Cuotas provisionales: (capacidad, período en milisegundos).
# El período dividido por la capacidad determina la reposición.
RATE_POLICIES = {
    "discovery_alias": ((6, 60000), (30, 60000)),
    "discovery_qr": ((10, 60000), (40, 60000)),
    "discovery_issue": ((3, 60000), (12, 60000)),
    "request_alias": ((4, 60000), (20, 60000)),
    "request_qr": ((4, 60000), (20, 60000)),
    "decision": ((12, 60000), (60, 60000)),
    "mutation": ((20, 60000), (60, 60000)),
    "read": ((60, 60000), (240, 60000)),
}

RATE_LIMIT_KEY_PREFIX = "heykids:contacts:rl:v1"
GLOBAL_USER_POLICY = (120, 60000)
GLOBAL_ORIGIN_POLICY = (300, 60000)


# GCRA / token bucket.
# KEYS contiene las cuatro cuotas.
# ARGV contiene pares (capacidad, intervalo de reposición en ms).
#
# Primero comprueba todas las cuotas y después las consume.
# Una denegación no consume parcialmente las otras cuotas.
# Redis TIME evita depender del reloj de cada proceso Django.
_RATE_LIMIT_LUA = """
local current = redis.call('TIME')
local now = current[1] * 1000
    + math.floor(current[2] / 1000)

local next_values = {}
local retry_ms = 0

for i = 1, #KEYS do
    local capacity = tonumber(ARGV[(i - 1) * 2 + 1])
    local period = tonumber(ARGV[(i - 1) * 2 + 2])

    local tat = tonumber(redis.call('GET', KEYS[i])) or now
    local next_tat = math.max(tat, now) + period

    local earliest = next_tat - capacity * period

    if earliest > now then
        retry_ms = math.max(
            retry_ms,
            math.ceil(earliest - now)
        )
    end

    next_values[i] = next_tat
end

if retry_ms > 0 then
    return {0, retry_ms}
end

for i = 1, #KEYS do
    local next_tat = next_values[i]
    local ttl = math.max(1, math.ceil(next_tat - now))

    redis.call(
        'SET',
        KEYS[i],
        next_tat,
        'PX',
        ttl
    )
end

return {1, 0}
"""


@lru_cache(maxsize=8)
def _redis_client(url):
    return Redis.from_url(
        url,
        socket_connect_timeout=1,
        socket_timeout=1,
        decode_responses=True,
    )


def _identity_digest(kind, value):
    """
    Evita almacenar UUID o direcciones IP en texto plano
    dentro de las claves de Redis.
    """
    message = f"contacts-rate-limit-v1:{kind}:{value}"

    return hmac.new(
        settings.SECRET_KEY.encode("utf-8"),
        message.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()


def _quota_arguments(policy):
    capacity, window_ms = policy

    if (
        capacity <= 0
        or window_ms <= 0
        or window_ms % capacity != 0
    ):
        raise ImproperlyConfigured(
            "Configuración inválida de cuotas de Contacts."
        )

    return capacity, window_ms // capacity


def consume_contact_quota(*, scope, user_id, origin):
    """
    Consume atómicamente cuatro cuotas:
    operación/CHILD, operación/origen, global/usuario
    y global/origen.

    Devuelve None si se permite la operación.
    Lanza Throttled o ContactRateLimitUnavailable si se deniega.
    """

    if scope not in RATE_POLICIES:
        raise ImproperlyConfigured(
            "Scope de rate limiting desconocido."
        )

    try:
        normalized_user = str(UUID(str(user_id)))
        normalized_origin = str(ipaddress.ip_address(origin))
    except (TypeError, ValueError, AttributeError):
        raise ContactRateLimitUnavailable() from None

    user_digest = _identity_digest("user", normalized_user)
    origin_digest = _identity_digest("origin", normalized_origin)

    prefix = RATE_LIMIT_KEY_PREFIX

    keys = [
        f"{prefix}:{scope}:user:{user_digest}",
        f"{prefix}:{scope}:origin:{origin_digest}",
        f"{prefix}:global:user:{user_digest}",
        f"{prefix}:global:origin:{origin_digest}",
    ]

    user_policy, origin_policy = RATE_POLICIES[scope]

    arguments = []
    for policy in (
        user_policy,
        origin_policy,
        GLOBAL_USER_POLICY,
        GLOBAL_ORIGIN_POLICY,
    ):
        arguments.extend(_quota_arguments(policy))

    try:
        result = _redis_client(
            settings.CONTACTS_RATE_LIMIT_REDIS_URL
        ).eval(
            _RATE_LIMIT_LUA,
            len(keys),
            *keys,
            *arguments,
        )
    except RedisError as exc:
        raise ContactRateLimitUnavailable() from exc

    if not isinstance(result, (list, tuple)) or len(result) != 2:
        raise ContactRateLimitUnavailable()

    try:
        allowed = int(result[0])
        retry_ms = int(result[1])
    except (TypeError, ValueError):
        raise ContactRateLimitUnavailable() from None

    if allowed == 1:
        return

    if allowed != 0 or retry_ms < 0:
        raise ContactRateLimitUnavailable()

    raise Throttled(
        wait=max(1, math.ceil(retry_ms / 1000)),
        detail="Demasiadas solicitudes. Intentá nuevamente más tarde.",
    )


class ContactsRateThrottle(BaseThrottle):
    """
    Se aplica explícitamente a cada APIView.

    El view debe declarar contact_rate_scope.
    El origen se obtiene de REMOTE_ADDR, sin confiar en
    X-Forwarded-For enviado por el cliente.
    """

    def allow_request(self, request, view):
        scope = getattr(view, "contact_rate_scope", None)

        if scope not in RATE_POLICIES:
            raise ImproperlyConfigured(
                "El endpoint no declaró un scope de Contacts válido."
            )

        user = request.user

        if (
            not user
            or not user.is_authenticated
            or user.pk is None
        ):
            raise NotAuthenticated()

        consume_contact_quota(
            scope=scope,
            user_id=user.pk,
            origin=request.META.get("REMOTE_ADDR", ""),
        )

        return True
