"""M4.5.17C1: resolución interna CHILD_ADULT (sin endpoints ni envío).

La conversación es un recurso histórico del menor; crear una nueva exige
una autorización actual, comprobada dentro de la compuerta compartida.
"""
import uuid
from dataclasses import dataclass

from modules.accounts.models import User, UserType
from modules.common.locking import authorization_transaction
from modules.messaging.authorization import current_communication_authorization
from modules.messaging.exceptions import (
    CommunicationUnavailableError,
    ConversationNotFoundError,
    ConversationScopeError,
)
from modules.messaging.models import Conversation, ConversationType


@dataclass(frozen=True)
class ResolveAdultConversationResult:
    conversation: Conversation
    created: bool


def resolve_child_adult_conversation(*, child, adult_id):
    """Devuelve historial propio o crea una única conversación autorizada.

    Exclusivamente para un actor CHILD. La lectura de mensajes y el envío
    tienen controles separados; resolver no concede ningún permiso posterior.
    """
    if not isinstance(child, User) or child.pk is None:
        raise ConversationScopeError("El actor no posee acceso a Messaging.")
    try:
        normalized_adult_id = uuid.UUID(str(adult_id))
    except (TypeError, ValueError, AttributeError) as exc:
        raise ConversationNotFoundError("Recurso no disponible.") from exc

    with authorization_transaction():
        current_child = User.objects.filter(
            pk=child.pk, user_type=UserType.CHILD, is_active=True,
        ).first()
        if current_child is None:
            raise ConversationScopeError("El actor no posee acceso a Messaging.")

        # El tipo se verifica incluso para una conversación histórica.
        adult = User.objects.filter(
            pk=normalized_adult_id, user_type=UserType.ADULT,
        ).first()
        if adult is None:
            raise ConversationNotFoundError("Recurso no disponible.")

        existing = Conversation.objects.select_for_update().filter(
            conversation_type=ConversationType.CHILD_ADULT,
            child_id=current_child.pk,
            adult_id=adult.pk,
        ).first()
        if existing is not None:
            # Solo el menor participante recupera aquí su propio historial.
            # Esto NO autoriza enviar mensajes, ni acceder al historial adulto.
            return ResolveAdultConversationResult(existing, False)

        authorization = current_communication_authorization(
            child_id=current_child.pk, counterpart_id=adult.pk,
        )
        if (
            authorization is None
            or authorization.authorization_type not in {
                "GUARDIAN_RELATIONSHIP", "ADULT_CONTACT_RELATIONSHIP",
            }
            or authorization.child_id != current_child.pk
            or authorization.counterpart_id != adult.pk
        ):
            raise CommunicationUnavailableError(
                "La comunicación no está disponible."
            )

        conversation = Conversation.objects.create(
            conversation_type=ConversationType.CHILD_ADULT,
            child=current_child,
            adult=adult,
        )
        # Resolver nunca materializa ConversationKey ni Message.
        return ResolveAdultConversationResult(conversation, True)
