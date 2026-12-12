"""
Autenticación efímera WebSocket de Messaging.

El Access JWT nunca se presenta directamente al WebSocket.
REST emite un ticket opaco single-use y Redis conserva
únicamente SHA-256(ticket).

Redis DB1 es estado efímero. PostgreSQL continúa siendo
autoritativo para el User.
"""

import base64
import hashlib
import json
import secrets
from dataclasses import dataclass
from functools import lru_cache
from uuid import UUID

from django.conf import settings
from django.utils import timezone

from redis import Redis
from modules.common.redis_policy import (
    sync_redis_options,
    validate_redis_url,
)
from redis.exceptions import RedisError

from modules.accounts.models import (
    User,
    UserType,
)


WS_TICKET_KEY_PREFIX = (
    "heykids:messaging:ws-ticket:v1"
)

WS_TICKET_BYTES = 32
WS_TICKET_MAX_TTL_SECONDS = 60


class WSTicketError(Exception):
    """Error base del mecanismo de tickets."""


class WSTicketUnavailableError(WSTicketError):
    """Redis o el estado interno del ticket no es utilizable."""


class WSTicketAccessExpiredError(WSTicketError):
    """La credencial Access ya no permite emitir un ticket."""


@dataclass(frozen=True)
class IssuedWSTicket:
    ticket: str
    expires_in: int


@dataclass(frozen=True)
class ConsumedWSTicket:
    user: User
    access_expires_at: int
    issued_at: int


@lru_cache(maxsize=4)
def _redis_client(url):
    return Redis.from_url(
        validate_redis_url(url),
        **sync_redis_options(),
    )


def _ticket_digest(raw_ticket):
    return hashlib.sha256(
        raw_ticket.encode("ascii")
    ).hexdigest()


def _ticket_key(raw_ticket):
    return (
        f"{WS_TICKET_KEY_PREFIX}:"
        f"{_ticket_digest(raw_ticket)}"
    )


def _is_valid_raw_ticket(raw_ticket):
    if (
        not isinstance(raw_ticket, str)
        or not raw_ticket
        or len(raw_ticket) > 128
    ):
        return False

    try:
        encoded = raw_ticket.encode("ascii")
        padding = b"=" * (
            (-len(encoded)) % 4
        )

        decoded = base64.b64decode(
            encoded + padding,
            altchars=b"-_",
            validate=True,
        )
    except (
        UnicodeEncodeError,
        ValueError,
    ):
        return False

    return len(decoded) == WS_TICKET_BYTES


def issue_ws_ticket(
    *,
    user_id,
    access_expires_at,
):
    """
    Emite un ticket opaco de 256 bits.

    El vencimiento físico de Redis usa PXAT para que el ticket
    nunca sobreviva al deadline absoluto del Access JWT.
    """

    try:
        normalized_user_id = str(
            UUID(str(user_id))
        )
    except (
        TypeError,
        ValueError,
        AttributeError,
    ) as exc:
        raise WSTicketUnavailableError(
            "Identidad inválida."
        ) from exc

    if (
        isinstance(access_expires_at, bool)
        or not isinstance(access_expires_at, int)
    ):
        raise WSTicketAccessExpiredError(
            "Access no disponible."
        )

    try:
        client = _redis_client(
            settings.MESSAGING_WS_REDIS_URL
        )

        redis_time = client.time()
        now_seconds = int(redis_time[0])
        now_microseconds = int(redis_time[1])
    except (
        RedisError,
        TypeError,
        ValueError,
        IndexError,
    ) as exc:
        raise WSTicketUnavailableError(
            "Estado efímero no disponible."
        ) from exc

    now_ms = (
        now_seconds * 1000
        + now_microseconds // 1000
    )

    access_deadline_ms = (
        access_expires_at * 1000
    )

    expires_at_ms = min(
        now_ms
        + WS_TICKET_MAX_TTL_SECONDS * 1000,
        access_deadline_ms,
    )

    ttl_ms = expires_at_ms - now_ms

    # Evitamos entregar tickets con menos de un segundo útil.
    if ttl_ms < 1000:
        raise WSTicketAccessExpiredError(
            "Access no disponible."
        )

    expires_in = min(
        WS_TICKET_MAX_TTL_SECONDS,
        ttl_ms // 1000,
    )

    payload = json.dumps(
        {
            "user_id": normalized_user_id,
            "access_expires_at": (
                access_expires_at
            ),
            "issued_at": now_seconds,
        },
        separators=(",", ":"),
        sort_keys=True,
    )

    # Una colisión criptográfica es prácticamente imposible,
    # pero NX mantiene la propiedad de no sobrescribir estado.
    for _ in range(3):
        raw_ticket = secrets.token_urlsafe(
            WS_TICKET_BYTES
        )

        try:
            created = client.set(
                _ticket_key(raw_ticket),
                payload,
                nx=True,
                pxat=expires_at_ms,
            )
        except RedisError as exc:
            raise WSTicketUnavailableError(
                "Estado efímero no disponible."
            ) from exc

        if created:
            return IssuedWSTicket(
                ticket=raw_ticket,
                expires_in=expires_in,
            )

    raise WSTicketUnavailableError(
        "No se pudo emitir el ticket."
    )


def consume_ws_ticket(
    *,
    raw_ticket,
):
    """
    Consume atómicamente un ticket mediante Redis GETDEL.

    Retorna None para ticket inválido, vencido, usado o para
    un User que ya no sea CHILD/ADULT activo.

    Redis/internal failure es distinguible y falla cerrado.
    """

    if not _is_valid_raw_ticket(
        raw_ticket
    ):
        return None

    try:
        stored = _redis_client(
            settings.MESSAGING_WS_REDIS_URL
        ).getdel(
            _ticket_key(raw_ticket)
        )
    except RedisError as exc:
        raise WSTicketUnavailableError(
            "Estado efímero no disponible."
        ) from exc

    if stored is None:
        return None

    try:
        payload = json.loads(stored)

        if (
            not isinstance(payload, dict)
            or set(payload) != {
                "user_id",
                "access_expires_at",
                "issued_at",
            }
        ):
            raise ValueError

        normalized_user_id = str(
            UUID(str(payload["user_id"]))
        )

        access_expires_at = payload[
            "access_expires_at"
        ]
        issued_at = payload["issued_at"]

        if (
            isinstance(access_expires_at, bool)
            or not isinstance(
                access_expires_at,
                int,
            )
            or isinstance(issued_at, bool)
            or not isinstance(
                issued_at,
                int,
            )
        ):
            raise ValueError

    except (
        TypeError,
        ValueError,
        KeyError,
        json.JSONDecodeError,
    ) as exc:
        raise WSTicketUnavailableError(
            "Estado efímero inválido."
        ) from exc

    # Defensa adicional: Redis debería haber expirado la key
    # antes del Access deadline, pero no confiamos sólo en TTL.
    if (
        timezone.now().timestamp()
        >= access_expires_at
    ):
        return None

    user = (
        User.objects
        .filter(
            pk=normalized_user_id,
            is_active=True,
            user_type__in=(UserType.CHILD, UserType.ADULT),
        )
        .first()
    )

    if user is None:
        return None

    return ConsumedWSTicket(
        user=user,
        access_expires_at=access_expires_at,
        issued_at=issued_at,
    )
