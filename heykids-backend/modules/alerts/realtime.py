"""M7.4-D: publicación técnica de avisos de Alerts.

Redis/Channels no es la fuente de verdad de las alertas.
La aceptación de group_send no acredita recepción del cliente.
"""

import logging
from uuid import UUID

from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer

from modules.messaging.realtime import messaging_user_group_name


logger = logging.getLogger(__name__)

INTERNAL_ALERTS_REFRESH = "internal.alerts_refresh"


def publish_alert_refresh(*, delivery_id, recipient_id) -> bool:
    """Publica una señal técnica mínima en el grupo del usuario.

    Debe invocarse fuera de authorization_transaction().
    No incluye contenido del mensaje ni datos del menor.
    """

    if (
        not isinstance(delivery_id, UUID)
        or not delivery_id.int
        or not isinstance(recipient_id, UUID)
        or not recipient_id.int
    ):
        return False

    layer = get_channel_layer()

    if layer is None:
        logger.error(
            "Alert realtime sin Channel Layer. delivery_id=%s",
            delivery_id,
        )
        return False

    event = {
        "type": INTERNAL_ALERTS_REFRESH,
        "delivery_id": str(delivery_id),
    }

    try:
        async_to_sync(layer.group_send)(
            messaging_user_group_name(recipient_id),
            event,
        )
    except Exception as exc:
        logger.error(
            "Falló publicación de aviso Alerts. "
            "delivery_id=%s error_type=%s",
            delivery_id,
            type(exc).__name__,
        )
        return False

    return True
