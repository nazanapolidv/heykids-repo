"""M7.4-C: máquina de estados de entrega, sin operaciones de red.

La adquisición y finalización usan la compuerta compartida.
El transporte se invocará fuera de las transacciones.
"""

import uuid
from dataclasses import dataclass
from datetime import timedelta

from django.db.models import Q
from django.utils import timezone

from modules.alerts.models import (
    AlertDelivery,
    AlertDeliveryErrorCode,
    AlertDeliveryStatus,
)
from modules.alerts.read_services import _authorized_grant
from modules.common.locking import authorization_transaction


MAX_ATTEMPTS = 5
LEASE_SECONDS = 120
BASE_RETRY_SECONDS = 30
MAX_RETRY_SECONDS = 900

PENDING_STATES = (
    AlertDeliveryStatus.PENDING,
    AlertDeliveryStatus.RETRY,
)

TRANSPORT_FAILURE_CODES = (
    AlertDeliveryErrorCode.TRANSPORT_FAILED,
    AlertDeliveryErrorCode.TRANSPORT_UNAVAILABLE,
)


@dataclass(frozen=True)
class ClaimedAlertDelivery:
    delivery_id: uuid.UUID
    lease_token: uuid.UUID
    alert_id: uuid.UUID
    recipient_id: uuid.UUID
    attempt_count: int


def _due_filter(now):
    return (
        Q(
            status__in=PENDING_STATES,
            next_attempt_at__lte=now,
        )
        | Q(
            status=AlertDeliveryStatus.PROCESSING,
            lease_until__lte=now,
        )
    )


def get_due_alert_delivery_ids(*, limit=50):
    """Escaneo orientativo: reclamar cada ID revalida su estado."""

    if (
        not isinstance(limit, int)
        or isinstance(limit, bool)
        or not 1 <= limit <= 100
    ):
        raise ValueError("Límite de procesamiento inválido.")

    now = timezone.now()

    return tuple(
        AlertDelivery.objects
        .filter(_due_filter(now))
        .order_by("created_at", "pk")
        .values_list("pk", flat=True)[:limit]
    )


def _cancel(delivery):
    delivery.status = AlertDeliveryStatus.CANCELLED
    delivery.next_attempt_at = None
    delivery.lease_token = None
    delivery.lease_until = None
    delivery.last_error_code = (
        AlertDeliveryErrorCode.AUTHORIZATION_LOST
    )
    delivery.save(update_fields=[
        "status",
        "next_attempt_at",
        "lease_token",
        "lease_until",
        "last_error_code",
        "updated_at",
    ])


def _exhaust(delivery):
    delivery.status = AlertDeliveryStatus.EXHAUSTED
    delivery.next_attempt_at = None
    delivery.lease_token = None
    delivery.lease_until = None
    delivery.last_error_code = (
        AlertDeliveryErrorCode.ATTEMPT_LIMIT
    )
    delivery.save(update_fields=[
        "status",
        "next_attempt_at",
        "lease_token",
        "lease_until",
        "last_error_code",
        "updated_at",
    ])


def _still_authorized(delivery):
    grant = delivery.recipient_grant

    if grant.access_revoked_at is not None:
        return False

    authorized = _authorized_grant(
        alert_id=grant.alert_id,
        guardian_id=grant.recipient_id,
        for_update=True,
    )

    return (
        authorized is not None
        and authorized.pk == grant.pk
    )


def claim_alert_delivery(*, delivery_id):
    """Reserva un intento sin publicar ni enviar nada.

    Un lease vencido puede recuperarse.
    Un trabajo sin autorización se cancela.
    """

    if not isinstance(delivery_id, uuid.UUID):
        return None

    with authorization_transaction():
        delivery = (
            AlertDelivery.objects
            .select_for_update()
            .select_related("recipient_grant")
            .filter(pk=delivery_id)
            .first()
        )

        if delivery is None:
            return None

        now = timezone.now()

        if not AlertDelivery.objects.filter(
            pk=delivery.pk,
        ).filter(_due_filter(now)).exists():
            return None

        if not _still_authorized(delivery):
            _cancel(delivery)
            return None

        if delivery.attempt_count >= MAX_ATTEMPTS:
            _exhaust(delivery)
            return None

        lease_token = uuid.uuid4()

        delivery.status = AlertDeliveryStatus.PROCESSING
        delivery.attempt_count += 1
        delivery.next_attempt_at = None
        delivery.lease_token = lease_token
        delivery.lease_until = (
            now + timedelta(seconds=LEASE_SECONDS)
        )
        delivery.last_error_code = ""

        delivery.save(update_fields=[
            "status",
            "attempt_count",
            "next_attempt_at",
            "lease_token",
            "lease_until",
            "last_error_code",
            "updated_at",
        ])

        return ClaimedAlertDelivery(
            delivery_id=delivery.pk,
            lease_token=lease_token,
            alert_id=delivery.recipient_grant.alert_id,
            recipient_id=delivery.recipient_grant.recipient_id,
            attempt_count=delivery.attempt_count,
        )


def complete_alert_delivery_attempt(
    *,
    delivery_id,
    lease_token,
    transport_accepted,
    error_code=None,
):
    """Finaliza exclusivamente el lease vigente.

    Devuelve False si el lease venció, cambió o fue revocado.
    Nunca interpreta aceptación del transporte como recepción.
    """

    if not isinstance(transport_accepted, bool):
        raise ValueError("Resultado del transporte inválido.")

    if transport_accepted and error_code is not None:
        raise ValueError("Una aceptación no admite error.")

    if (
        not transport_accepted
        and error_code is not None
        and error_code not in TRANSPORT_FAILURE_CODES
    ):
        raise ValueError("Código de error no permitido.")

    if (
        not isinstance(delivery_id, uuid.UUID)
        or not isinstance(lease_token, uuid.UUID)
    ):
        return False

    with authorization_transaction():
        delivery = (
            AlertDelivery.objects
            .select_for_update()
            .select_related("recipient_grant")
            .filter(pk=delivery_id)
            .first()
        )

        if (
            delivery is None
            or delivery.status != AlertDeliveryStatus.PROCESSING
            or delivery.lease_token != lease_token
        ):
            return False

        now = timezone.now()

        if (
            delivery.lease_until is None
            or delivery.lease_until <= now
        ):
            # Un worker con lease vencido nunca confirma
            # después de perder su derecho al trabajo.
            return False

        if not _still_authorized(delivery):
            _cancel(delivery)
            return False

        delivery.lease_token = None
        delivery.lease_until = None
        delivery.next_attempt_at = None

        if transport_accepted:
            delivery.status = (
                AlertDeliveryStatus.TRANSPORT_ACCEPTED
            )
            delivery.transport_accepted_at = now
            delivery.last_error_code = ""
        elif delivery.attempt_count >= MAX_ATTEMPTS:
            delivery.status = AlertDeliveryStatus.EXHAUSTED
            delivery.last_error_code = (
                AlertDeliveryErrorCode.ATTEMPT_LIMIT
            )
        else:
            delivery.status = AlertDeliveryStatus.RETRY

            delay = min(
                BASE_RETRY_SECONDS * (
                    2 ** (delivery.attempt_count - 1)
                ),
                MAX_RETRY_SECONDS,
            )

            delivery.next_attempt_at = (
                now + timedelta(seconds=delay)
            )

            delivery.last_error_code = (
                error_code
                or AlertDeliveryErrorCode.TRANSPORT_FAILED
            )

        delivery.save(update_fields=[
            "status",
            "lease_token",
            "lease_until",
            "next_attempt_at",
            "transport_accepted_at",
            "last_error_code",
            "updated_at",
        ])

        return True
