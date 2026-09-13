"""
Rate limiting REST de Messaging.

Políticas M4:
- conversation_resolve: 20 CHILD / 80 origin por minuto
- read:                 120 CHILD / 360 origin por minuto
- message_create:        30 CHILD / 120 origin por minuto
- ws_ticket_issue:       10 CHILD / 60 origin por minuto
- global:               180 CHILD / 600 origin por minuto

POST Message tiene semántica especial:
la cuota global se consume al admitir la request,
pero message_create sólo cuando send_message confirma
que no es un replay idempotente.
"""

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured

from rest_framework.exceptions import (
    NotAuthenticated,
)
from rest_framework.throttling import BaseThrottle

from modules.common.rate_limiting import (
    consume_origin_rate_limit_quota,
    consume_rate_limit_quotas,
    get_rate_limit_redis_client,
)

from .exceptions import (
    MessagingServiceUnavailableAPIError,
)


RATE_POLICIES = {
    "conversation_resolve": (
        (20, 60000),
        (80, 60000),
    ),
    "read": (
        (120, 60000),
        (360, 60000),
    ),
    "message_create": (
        (30, 60000),
        (120, 60000),
    ),
    "ws_ticket_issue": (
        (10, 60000),
        (60, 60000),
    ),
}

RATE_LIMIT_KEY_PREFIX = "heykids:messaging:rl:v1"

GLOBAL_USER_POLICY = (
    180,
    60000,
)
GLOBAL_ORIGIN_POLICY = (
    600,
    60000,
)

# WebSocket handshake pre-auth.
# Sólo se limita por identidad de red.
WS_HANDSHAKE_ORIGIN_POLICY = (
    60,
    60000,
)


_IDENTITY_DOMAIN = "messaging-rate-limit-v1"


class MessagingRateLimitUnavailable(
    MessagingServiceUnavailableAPIError
):
    """
    Dependencia de rate limiting no disponible.

    Externamente conserva el contrato 503 service_unavailable.
    """


def _redis_client(url):
    return get_rate_limit_redis_client(url)


def _consume(
    *,
    user_id,
    origin,
    quota_sets,
):
    return consume_rate_limit_quotas(
        redis_url=(
            settings.MESSAGING_RATE_LIMIT_REDIS_URL
        ),
        key_prefix=RATE_LIMIT_KEY_PREFIX,
        identity_domain=_IDENTITY_DOMAIN,
        user_id=user_id,
        origin=origin,
        quota_sets=quota_sets,
        unavailable_exception_factory=(
            MessagingRateLimitUnavailable
        ),
        configuration_name="Messaging",
        client_factory=_redis_client,
    )


def consume_ws_handshake_quota(
    *,
    origin,
):
    """
    Consume la cuota pre-auth del handshake WebSocket.

    Sólo utiliza la identidad de red porque en este punto
    todavía no existe un User autenticado.
    """

    return consume_origin_rate_limit_quota(
        redis_url=(
            settings.MESSAGING_RATE_LIMIT_REDIS_URL
        ),
        key_prefix=RATE_LIMIT_KEY_PREFIX,
        identity_domain=_IDENTITY_DOMAIN,
        scope="ws_handshake",
        origin=origin,
        policy=WS_HANDSHAKE_ORIGIN_POLICY,
        unavailable_exception_factory=(
            MessagingRateLimitUnavailable
        ),
        configuration_name=(
            "Messaging WebSocket"
        ),
        client_factory=_redis_client,
    )


def consume_messaging_global_quota(
    *,
    user_id,
    origin,
):
    """
    Consume exclusivamente el envelope global de Messaging.
    """

    return _consume(
        user_id=user_id,
        origin=origin,
        quota_sets=(
            (
                "global",
                GLOBAL_USER_POLICY,
                GLOBAL_ORIGIN_POLICY,
            ),
        ),
    )


def consume_messaging_operation_quota(
    *,
    scope,
    user_id,
    origin,
    include_global=True,
):
    """
    Consume una cuota operacional.

    include_global=True:
        operación + global en una sola operación Lua.

    include_global=False:
        sólo operación.

    Este segundo modo se utiliza para message_create después
    de confirmar que la request no es un replay idempotente.
    """

    if scope not in RATE_POLICIES:
        raise ImproperlyConfigured(
            "Scope de rate limiting de Messaging desconocido."
        )

    user_policy, origin_policy = RATE_POLICIES[
        scope
    ]

    quota_sets = [
        (
            scope,
            user_policy,
            origin_policy,
        )
    ]

    if include_global:
        quota_sets.append(
            (
                "global",
                GLOBAL_USER_POLICY,
                GLOBAL_ORIGIN_POLICY,
            )
        )

    return _consume(
        user_id=user_id,
        origin=origin,
        quota_sets=tuple(quota_sets),
    )


class MessagingRateThrottle(BaseThrottle):
    """
    Envelope REST de Messaging.

    Para message_create sólo consume global.
    La cuota operacional se consume dentro del command path
    después de resolver idempotencia definitivamente.
    """

    def allow_request(
        self,
        request,
        view,
    ):
        scope = view.get_messaging_rate_scope(
            request
        )

        if scope not in RATE_POLICIES:
            raise ImproperlyConfigured(
                "El endpoint no declaró un scope "
                "de Messaging válido."
            )

        user = request.user

        if (
            not user
            or not user.is_authenticated
            or user.pk is None
        ):
            raise NotAuthenticated()

        origin = request.META.get(
            "REMOTE_ADDR",
            "",
        )

        if scope == "message_create":
            consume_messaging_global_quota(
                user_id=user.pk,
                origin=origin,
            )
        else:
            consume_messaging_operation_quota(
                scope=scope,
                user_id=user.pk,
                origin=origin,
                include_global=True,
            )

        return True
