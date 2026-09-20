"""M4.5: revalidación antes de cada entrega realtime de mensajes CHILD_ADULT.

No se reutilizan decisiones tomadas en el handshake ni se entrega historial al
adulto suspendido. El evento del Channel Layer contiene solo IDs técnicos.
"""
from uuid import UUID

from modules.accounts.models import UserType
from modules.common.locking import authorization_transaction
from modules.messaging.adult_message_services import (
    _authorization, _decrypt, _participant,
)
from modules.messaging.crypto import EnvKeyProvider
from modules.messaging.dto import MessageView
from modules.messaging.exceptions import (
    ConversationScopeError, CommunicationUnavailableError,
)
from modules.messaging.models import Conversation, ConversationType, Message
from modules.messaging.pagination import MessagePageItem, encode_message_cursor
from modules.messaging.read_services import get_realtime_message_for_child


def get_realtime_message_for_participant(*, actor, conversation_id, message_id):
    """Payload autorizado para socket user-scoped, o None para evento no entregable.

    CHILD_CHILD mantiene el procedimiento M4 sin alteraciones. Para CHILD_ADULT,
    validar autorización ACTUAL y descifrar dentro de la compuerta compartida.
    La conversación por sí sola, y el historial conservado, no dan permiso WS.
    """
    try:
        conversation_uuid = UUID(str(conversation_id))
        message_uuid = UUID(str(message_id))
    except (TypeError, ValueError, AttributeError):
        return None

    conversation_type = (Conversation.objects.filter(pk=conversation_uuid)
                         .values_list('conversation_type', flat=True).first())
    if conversation_type == ConversationType.CHILD_CHILD:
        if actor.user_type != UserType.CHILD:
            return None
        return get_realtime_message_for_child(
            child=actor, conversation_id=conversation_uuid,
            message_id=message_uuid,
        )
    if conversation_type != ConversationType.CHILD_ADULT:
        return None

    with authorization_transaction():
        # Volver a obtener el registro dentro de la compuerta. Nunca se confía
        # en una decisión de autorización obtenida fuera de ella.
        conversation = Conversation.objects.filter(
            pk=conversation_uuid,
            conversation_type=ConversationType.CHILD_ADULT,
        ).first()
        if conversation is None:
            return None

        # Obliga a ser participante activo y con el tipo de cuenta correcto.
        try:
            current_actor = _participant(conversation=conversation, actor=actor)
        except ConversationScopeError:
            raise
        except Exception:
            # _participant oculta deliberadamente la identidad de terceros.
            return None
        try:
            _authorization(conversation)
        except CommunicationUnavailableError:
            # Un evento encolado antes de la suspensión/revocación no autoriza
            # entregar mensajes después de que se retiró el permiso.
            return None
        message = (Message.objects.filter(
            pk=message_uuid, conversation_id=conversation.pk,
        ).select_related('conversation_key').first())
        if message is None:
            return None

        view = MessageView(
            id=message.pk,
            conversation_id=conversation.pk,
            sequence=message.sequence,
            body=_decrypt(message=message, provider=EnvKeyProvider()),
            sent_by_me=message.sender_id == current_actor.pk,
            client_message_id=(message.client_message_id
                               if message.sender_id == current_actor.pk else None),
            created_at=message.created_at,
        )
        return MessagePageItem(
            message=view,
            cursor=encode_message_cursor(
                conversation_id=conversation.pk,
                sequence=message.sequence,
                message_id=message.pk,
            ),
        )
