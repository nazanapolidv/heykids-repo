"""
Motor común de rate limiting distribuido.

Implementa GCRA sobre Redis mediante una única operación Lua.

Propiedades:
- Redis TIME como reloj autoritativo.
- consumo atómico de todas las cuotas solicitadas.
- una denegación no consume parcialmente otras cuotas.
- identidades anonimizadas mediante HMAC-SHA256.
- sin fallback local.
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
from modules.common.redis_policy import (
    sync_redis_options,
    validate_redis_url,
)
from redis.exceptions import RedisError

from rest_framework.exceptions import Throttled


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
    local ttl = math.max(
        1,
        math.ceil(next_tat - now)
    )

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
def get_rate_limit_redis_client(url):
    return Redis.from_url(
        validate_redis_url(url),
        **sync_redis_options(),
    )


def _identity_digest(
    *,
    domain,
    kind,
    value,
):
    """
    Evita persistir UUID o direcciones IP en texto plano
    dentro de las claves Redis.
    """

    message = f"{domain}:{kind}:{value}"

    return hmac.new(
        settings.SECRET_KEY.encode("utf-8"),
        message.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()


def _quota_arguments(
    policy,
    *,
    configuration_name,
):
    capacity, window_ms = policy

    if (
        not isinstance(capacity, int)
        or isinstance(capacity, bool)
        or not isinstance(window_ms, int)
        or isinstance(window_ms, bool)
        or capacity <= 0
        or window_ms <= 0
    ):
        raise ImproperlyConfigured(
            "Configuración inválida de cuotas "
            f"de {configuration_name}."
        )

    # GCRA admite intervalos de emisión fraccionarios.
    #
    # Esto es necesario, por ejemplo, para políticas como:
    #   180 / 60000 ms
    #   360 / 60000 ms
    #
    # Redis Lua utiliza números double y tonumber() acepta
    # correctamente estos valores.
    return (
        capacity,
        window_ms / capacity,
    )


def consume_rate_limit_quotas(
    *,
    redis_url,
    key_prefix,
    identity_domain,
    user_id,
    origin,
    quota_sets,
    unavailable_exception_factory,
    configuration_name,
    client_factory=get_rate_limit_redis_client,
):
    """
    Consume atómicamente una o más familias de cuotas.

    quota_sets:
        iterable de:
        (
            scope,
            user_policy,
            origin_policy,
        )

    Cada familia genera dos cuotas:
        scope/user
        scope/origin

    Ejemplo:
        (
            ("read", (120, 60000), (360, 60000)),
            ("global", (180, 60000), (600, 60000)),
        )

    Devuelve None cuando todas las cuotas permiten la request.

    Puede lanzar:
    - Throttled
    - la excepción producida por unavailable_exception_factory
    - ImproperlyConfigured
    """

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
        raise unavailable_exception_factory() from None

    if (
        not isinstance(key_prefix, str)
        or not key_prefix
        or not isinstance(identity_domain, str)
        or not identity_domain
    ):
        raise ImproperlyConfigured(
            "Configuración inválida de rate limiting "
            f"de {configuration_name}."
        )

    quota_sets = tuple(quota_sets)

    if not quota_sets:
        raise ImproperlyConfigured(
            "No se declararon cuotas de rate limiting "
            f"para {configuration_name}."
        )

    user_digest = _identity_digest(
        domain=identity_domain,
        kind="user",
        value=normalized_user,
    )
    origin_digest = _identity_digest(
        domain=identity_domain,
        kind="origin",
        value=normalized_origin,
    )

    keys = []
    arguments = []

    seen_scopes = set()

    for (
        scope,
        user_policy,
        origin_policy,
    ) in quota_sets:
        if (
            not isinstance(scope, str)
            or not scope
            or scope in seen_scopes
        ):
            raise ImproperlyConfigured(
                "Scope inválido o duplicado "
                f"de {configuration_name}."
            )

        seen_scopes.add(scope)

        keys.extend([
            (
                f"{key_prefix}:{scope}:"
                f"user:{user_digest}"
            ),
            (
                f"{key_prefix}:{scope}:"
                f"origin:{origin_digest}"
            ),
        ])

        arguments.extend(
            _quota_arguments(
                user_policy,
                configuration_name=configuration_name,
            )
        )
        arguments.extend(
            _quota_arguments(
                origin_policy,
                configuration_name=configuration_name,
            )
        )

    try:
        result = client_factory(
            redis_url
        ).eval(
            _RATE_LIMIT_LUA,
            len(keys),
            *keys,
            *arguments,
        )
    except RedisError as exc:
        raise unavailable_exception_factory() from exc

    if (
        not isinstance(
            result,
            (list, tuple),
        )
        or len(result) != 2
    ):
        raise unavailable_exception_factory()

    try:
        allowed = int(result[0])
        retry_ms = int(result[1])
    except (TypeError, ValueError):
        raise unavailable_exception_factory() from None

    if allowed == 1:
        return

    if (
        allowed != 0
        or retry_ms < 0
    ):
        raise unavailable_exception_factory()

    raise Throttled(
        wait=max(
            1,
            math.ceil(
                retry_ms / 1000
            ),
        ),
        detail=(
            "Demasiadas solicitudes. "
            "Intentá nuevamente más tarde."
        ),
    )



def consume_origin_rate_limit_quota(
    *,
    redis_url,
    key_prefix,
    identity_domain,
    scope,
    origin,
    policy,
    unavailable_exception_factory,
    configuration_name,
    client_factory=get_rate_limit_redis_client,
):
    """
    Consume una cuota GCRA basada exclusivamente en origen de red.

    Se utiliza para operaciones previas a autenticación, donde todavía
    no existe una identidad de User confiable.

    Conserva las mismas propiedades del motor común:
    - Redis TIME;
    - Lua atómico;
    - HMAC-SHA256 de la identidad;
    - fail-closed;
    - sin fallback local.
    """

    try:
        normalized_origin = str(
            ipaddress.ip_address(origin)
        )
    except (
        TypeError,
        ValueError,
        AttributeError,
    ):
        raise unavailable_exception_factory() from None

    if (
        not isinstance(key_prefix, str)
        or not key_prefix
        or not isinstance(identity_domain, str)
        or not identity_domain
        or not isinstance(scope, str)
        or not scope
    ):
        raise ImproperlyConfigured(
            "Configuración inválida de rate limiting "
            f"de {configuration_name}."
        )

    capacity, emission_interval = (
        _quota_arguments(
            policy,
            configuration_name=(
                configuration_name
            ),
        )
    )

    origin_digest = _identity_digest(
        domain=identity_domain,
        kind="origin",
        value=normalized_origin,
    )

    key = (
        f"{key_prefix}:{scope}:"
        f"origin:{origin_digest}"
    )

    try:
        result = client_factory(
            redis_url
        ).eval(
            _RATE_LIMIT_LUA,
            1,
            key,
            capacity,
            emission_interval,
        )
    except RedisError as exc:
        raise unavailable_exception_factory() from exc

    if (
        not isinstance(
            result,
            (list, tuple),
        )
        or len(result) != 2
    ):
        raise unavailable_exception_factory()

    try:
        allowed = int(result[0])
        retry_ms = int(result[1])
    except (TypeError, ValueError):
        raise unavailable_exception_factory() from None

    if allowed == 1:
        return

    if (
        allowed != 0
        or retry_ms < 0
    ):
        raise unavailable_exception_factory()

    raise Throttled(
        wait=max(
            1,
            math.ceil(
                retry_ms / 1000
            ),
        ),
        detail=(
            "Demasiadas solicitudes. "
            "Intentá nuevamente más tarde."
        ),
    )
