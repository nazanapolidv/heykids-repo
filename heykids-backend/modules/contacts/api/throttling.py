"""
Rate limiting de Contacts.

La política pertenece a Contacts.
El motor distribuido GCRA se comparte desde modules.common.
"""

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured

from rest_framework.exceptions import (
    APIException,
    NotAuthenticated,
)
from rest_framework.throttling import BaseThrottle

from modules.common.rate_limiting import (
    consume_rate_limit_quotas,
    get_rate_limit_redis_client,
)


class ContactRateLimitUnavailable(APIException):
    status_code = 503
    default_detail = "No se pudo completar la operación."
    default_code = "rate_limit_unavailable"


# Cuotas Contacts:
# (
#     (usuario: capacidad, ventana ms),
#     (origen: capacidad, ventana ms),
# )
RATE_POLICIES = {
    "discovery_alias": (
        (6, 60000),
        (30, 60000),
    ),
    "discovery_qr": (
        (10, 60000),
        (40, 60000),
    ),
    "discovery_issue": (
        (3, 60000),
        (12, 60000),
    ),
    "request_alias": (
        (4, 60000),
        (20, 60000),
    ),
    "request_qr": (
        (4, 60000),
        (20, 60000),
    ),
    "decision": (
        (12, 60000),
        (60, 60000),
    ),
    "mutation": (
        (20, 60000),
        (60, 60000),
    ),
    "read": (
        (60, 60000),
        (240, 60000),
    ),
}


RATE_LIMIT_KEY_PREFIX = "heykids:contacts:rl:v1"

GLOBAL_USER_POLICY = (
    120,
    60000,
)
GLOBAL_ORIGIN_POLICY = (
    300,
    60000,
)

_IDENTITY_DOMAIN = "contacts-rate-limit-v1"


# Se conserva este símbolo local deliberadamente.
#
# Los tests existentes y potencial instrumentación de Contacts
# pueden parchearlo sin conocer la implementación común.
def _redis_client(url):
    return get_rate_limit_redis_client(
        url
    )


def consume_contact_quota(
    *,
    scope,
    user_id,
    origin,
):
    """
    Consume atómicamente cuatro cuotas:

    - operación / CHILD
    - operación / origen
    - global / CHILD
    - global / origen

    Mantiene el contrato público existente de Contacts.
    """

    if scope not in RATE_POLICIES:
        raise ImproperlyConfigured(
            "Scope de rate limiting desconocido."
        )

    user_policy, origin_policy = (
        RATE_POLICIES[scope]
    )

    return consume_rate_limit_quotas(
        redis_url=(
            settings.CONTACTS_RATE_LIMIT_REDIS_URL
        ),
        key_prefix=RATE_LIMIT_KEY_PREFIX,
        identity_domain=_IDENTITY_DOMAIN,
        user_id=user_id,
        origin=origin,
        quota_sets=(
            (
                scope,
                user_policy,
                origin_policy,
            ),
            (
                "global",
                GLOBAL_USER_POLICY,
                GLOBAL_ORIGIN_POLICY,
            ),
        ),
        unavailable_exception_factory=(
            ContactRateLimitUnavailable
        ),
        configuration_name="Contacts",
        client_factory=_redis_client,
    )


class ContactsRateThrottle(BaseThrottle):
    """
    Throttle DRF de Contacts.

    El origen utiliza exclusivamente REMOTE_ADDR.
    X-Forwarded-For no es confiable en el deployment actual.
    """

    def allow_request(
        self,
        request,
        view,
    ):
        scope = getattr(
            view,
            "contact_rate_scope",
            None,
        )

        if scope not in RATE_POLICIES:
            raise ImproperlyConfigured(
                "El endpoint no declaró un scope "
                "de Contacts válido."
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
            origin=request.META.get(
                "REMOTE_ADDR",
                "",
            ),
        )

        return True
