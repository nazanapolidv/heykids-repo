"""
Infraestructura realtime de Messaging.

El Channel Layer transporta únicamente identidad técnica mínima.
Nunca se publica plaintext, ciphertext, claves ni credenciales.
"""

import logging

from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer


logger = logging.getLogger(__name__)


INTERNAL_MESSAGE_CREATED = "internal.message_created"


def messaging_user_group_name(user_id):
    """
    Grupo interno determinista por User.

    No forma parte del protocolo público WebSocket.
    """

    return f"messaging.user.{user_id}"


def dispatch_message_created(
    *,
    message_id,
    conversation_id,
    sender_id,
    recipient_id,
) -> bool:
    """
    Publica un evento técnico best-effort después del COMMIT.

    Un fallo del Channel Layer nunca puede invalidar el Message
    durable ya persistido en PostgreSQL.

    Retorna True sólo si todos los destinos fueron publicados.
    """

    layer = get_channel_layer()

    if layer is None:
        logger.error(
            "Messaging realtime sin Channel Layer. "
            "message_id=%s conversation_id=%s",
            message_id,
            conversation_id,
        )
        return False

    event = {
        "type": INTERNAL_MESSAGE_CREATED,
        "message_id": str(message_id),
        "conversation_id": str(
            conversation_id
        ),
    }

    delivered = True

    # dict.fromkeys conserva orden y evita duplicar un group
    # ante una entrada internamente inconsistente.
    user_ids = tuple(
        dict.fromkeys(
            (
                sender_id,
                recipient_id,
            )
        )
    )

    for user_id in user_ids:
        group_name = (
            messaging_user_group_name(
                user_id
            )
        )

        try:
            async_to_sync(
                layer.group_send
            )(
                group_name,
                event,
            )
        except Exception:
            delivered = False

            # Nunca loggear body, payload público, JWT,
            # raw ws-ticket ni material criptográfico.
            logger.exception(
                "Falló realtime dispatch. "
                "message_id=%s "
                "conversation_id=%s "
                "destination_user_id=%s",
                message_id,
                conversation_id,
                user_id,
            )

    return delivered
