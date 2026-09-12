from uuid import UUID

from modules.accounts.models import (
    User,
    UserType,
)
from modules.contacts.services import (
    get_current_communication_relationship,
)
from modules.messaging.crypto import (
    EnvKeyProvider,
    decrypt_message,
    unwrap_dek,
)
from modules.messaging.dto import (
    ConversationView,
    MessageView,
)
from modules.messaging.exceptions import (
    ConversationNotFoundError,
    ConversationScopeError,
    MessagingStateError,
)
from modules.messaging.selectors import (
    get_conversation_model_for_child,
    get_last_message_at,
    list_conversation_models_for_child,
    list_message_models,
)


def _provider_or_default(key_provider):
    if key_provider is not None:
        return key_provider

    return EnvKeyProvider()


def _normalize_conversation_id(value) -> UUID:
    try:
        return UUID(str(value))
    except (
        TypeError,
        ValueError,
        AttributeError,
    ) as exc:
        raise ConversationNotFoundError(
            "Conversation no disponible."
        ) from exc


def _get_current_child(child) -> User:
    """
    La lectura requiere una sesión perteneciente a un CHILD
    actualmente activo.

    Esto es distinto de exigir autorización actual para
    comunicarse con el counterpart.
    """

    if (
        not isinstance(child, User)
        or child.pk is None
    ):
        raise ConversationScopeError(
            "El actor no posee acceso a Messaging."
        )

    current_child = (
        User.objects
        .filter(
            pk=child.pk,
            user_type=UserType.CHILD,
            is_active=True,
        )
        .first()
    )

    if current_child is None:
        raise ConversationScopeError(
            "El actor no posee acceso a Messaging."
        )

    return current_child


def _get_scoped_conversation(
    *,
    child,
    conversation_id,
):
    current_child = _get_current_child(child)

    normalized_id = _normalize_conversation_id(
        conversation_id
    )

    conversation = get_conversation_model_for_child(
        child_id=current_child.pk,
        conversation_id=normalized_id,
    )

    if conversation is None:
        # Inexistente y ajena producen la misma respuesta
        # para evitar resource probing.
        raise ConversationNotFoundError(
            "Conversation no disponible."
        )

    return current_child, conversation


def _counterpart(
    *,
    conversation,
    child_id,
):
    pair = conversation.pair

    if child_id == pair.child_a_id:
        return pair.child_b

    if child_id == pair.child_b_id:
        return pair.child_a

    raise MessagingStateError(
        "Conversation con scope inconsistente."
    )


def _communication_enabled(
    *,
    child,
    counterpart,
) -> bool:
    """
    Estado ACTUAL de comunicación.

    No controla el acceso al historial.
    """

    return (
        get_current_communication_relationship(
            child_a=child,
            child_b=counterpart,
        )
        is not None
    )


def _conversation_to_view(
    *,
    conversation,
    child,
    last_message_at,
) -> ConversationView:
    counterpart = _counterpart(
        conversation=conversation,
        child_id=child.pk,
    )

    return ConversationView(
        id=conversation.pk,
        counterpart_alias=counterpart.alias,
        communication_enabled=(
            _communication_enabled(
                child=child,
                counterpart=counterpart,
            )
        ),
        created_at=conversation.created_at,
        last_message_at=last_message_at,
    )


def get_conversation_for_child(
    *,
    child,
    conversation_id,
) -> ConversationView:
    current_child, conversation = (
        _get_scoped_conversation(
            child=child,
            conversation_id=conversation_id,
        )
    )

    return _conversation_to_view(
        conversation=conversation,
        child=current_child,
        last_message_at=get_last_message_at(
            conversation_id=conversation.pk,
        ),
    )


def list_conversations_for_child(
    *,
    child,
) -> list[ConversationView]:
    current_child = _get_current_child(child)

    conversations = (
        list_conversation_models_for_child(
            child_id=current_child.pk,
        )
    )

    return [
        _conversation_to_view(
            conversation=conversation,
            child=current_child,
            last_message_at=(
                conversation.last_message_at_value
            ),
        )
        for conversation in conversations
    ]


def _decrypt_message(
    *,
    message,
    key_provider,
) -> str:
    key = message.conversation_key

    if (
        key.conversation_id
        != message.conversation_id
    ):
        raise MessagingStateError(
            "ConversationKey histórica inconsistente."
        )

    dek = unwrap_dek(
        wrapped_dek=bytes(key.wrapped_dek),
        nonce=bytes(key.wrap_nonce),
        conversation_key_id=key.pk,
        conversation_id=key.conversation_id,
        key_version=key.version,
        kek_version=key.kek_version,
        key_provider=key_provider,
    )

    return decrypt_message(
        ciphertext=bytes(message.ciphertext),
        nonce=bytes(message.nonce),
        dek=dek,
        message_id=message.pk,
        conversation_id=message.conversation_id,
        sender_id=message.sender_id,
        authorization_relationship_id=(
            message.authorization_relationship_id
        ),
        client_message_id=(
            message.client_message_id
        ),
        conversation_key_id=(
            message.conversation_key_id
        ),
    )


def list_messages_for_child(
    *,
    child,
    conversation_id,
    key_provider=None,
) -> list[MessageView]:
    current_child, conversation = (
        _get_scoped_conversation(
            child=child,
            conversation_id=conversation_id,
        )
    )

    provider = _provider_or_default(
        key_provider
    )

    messages = list_message_models(
        conversation_id=conversation.pk,
    )

    return [
        MessageView(
            id=message.pk,
            conversation_id=conversation.pk,
            sequence=message.sequence,
            body=_decrypt_message(
                message=message,
                key_provider=provider,
            ),
            sent_by_me=(
                message.sender_id
                == current_child.pk
            ),
            client_message_id=(
                message.client_message_id
                if message.sender_id
                == current_child.pk
                else None
            ),
            created_at=message.created_at,
        )
        for message in messages
    ]
