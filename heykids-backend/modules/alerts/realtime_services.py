"""M7.4-D: autorización actual de avisos WebSocket."""

from uuid import UUID

from modules.alerts.models import (
    AlertDelivery,
    AlertDeliveryStatus,
)
from modules.alerts.read_services import _authorized_grant
from modules.common.locking import authorization_transaction


REFRESH_ELIGIBLE_STATUSES = (
    AlertDeliveryStatus.PROCESSING,
    AlertDeliveryStatus.TRANSPORT_ACCEPTED,
)


def _parse_uuid(value):
    if isinstance(value, UUID):
        return value if value.int else None

    if not isinstance(value, str):
        return None

    try:
        parsed = UUID(value)
    except ValueError:
        return None

    return parsed if parsed.int else None


def can_receive_alert_refresh(*, delivery_id, recipient_id):
    """Revalida en PostgreSQL antes de emitir alerts.refresh.

    El evento de Redis no constituye autorización.
    No descifra mensajes ni devuelve metadatos de la alerta.
    """

    delivery_uuid = _parse_uuid(delivery_id)
    recipient_uuid = _parse_uuid(recipient_id)

    if delivery_uuid is None or recipient_uuid is None:
        return False

    with authorization_transaction():
        delivery = (
            AlertDelivery.objects
            .select_related("recipient_grant")
            .filter(
                pk=delivery_uuid,
                status__in=REFRESH_ELIGIBLE_STATUSES,
            )
            .first()
        )

        if delivery is None:
            return False

        grant = delivery.recipient_grant

        if (
            grant.recipient_id != recipient_uuid
            or grant.access_revoked_at is not None
        ):
            return False

        authorized = _authorized_grant(
            alert_id=grant.alert_id,
            guardian_id=recipient_uuid,
        )

        return (
            authorized is not None
            and authorized.pk == grant.pk
        )
