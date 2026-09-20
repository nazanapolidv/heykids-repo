from uuid import UUID

from modules.accounts.models import (
    User,
    UserType,
)
from modules.common.locking import (
    authorization_transaction,
)
from modules.contacts.models import ContactRelationship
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
    InvalidCursorError,
    MessagingInvalidRequestError,
    MessagingStateError,
)
from modules.messaging.pagination import (
    CONVERSATION_PAGE_SIZE,
    DEFAULT_MESSAGE_PAGE_LIMIT,
    MAX_MESSAGE_PAGE_LIMIT,
    ConversationPage,
    MessagePage,
    MessagePageItem,
    decode_conversation_cursor,
    decode_message_cursor,
    encode_conversation_cursor,
    encode_message_cursor,
)
from modules.messaging.selectors import (
    get_conversation_model_for_child,
    get_last_message_at,
    get_message_model,
    list_conversation_models_for_child,
    list_conversation_models_page_for_child,
    list_message_models,
    list_message_models_page,
    message_cursor_anchor_exists,
)
from modules.messaging.authorization import (
    current_communication_authorization,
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
    """Estado informativo de comunicación CHILD_CHILD.

    No concede autorización para enviar mensajes.
    Cada SEND y entrega realtime revalida el permiso dentro
    de su propia compuerta transaccional.
    """

    authorization = current_communication_authorization(
        child_id=child.pk,
        counterpart_id=counterpart.pk,
    )

    return (
        authorization is not None
        and authorization.conversation_type == "CHILD_CHILD"
        and authorization.authorization_type == "CONTACT_RELATIONSHIP"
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


def _message_to_view(
    *,
    message,
    current_child,
    key_provider,
) -> MessageView:
    return MessageView(
        id=message.pk,
        conversation_id=message.conversation_id,
        sequence=message.sequence,
        body=_decrypt_message(
            message=message,
            key_provider=key_provider,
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


def get_message_page_for_child(
    *,
    child,
    conversation_id,
    before=None,
    after=None,
    limit=DEFAULT_MESSAGE_PAGE_LIMIT,
    key_provider=None,
) -> MessagePage:
    """
    Historial paginado M4.

    El scope de Conversation se resuelve antes de interpretar
    cursor/query para no filtrar información de recursos ajenos.
    """

    current_child, conversation = (
        _get_scoped_conversation(
            child=child,
            conversation_id=conversation_id,
        )
    )

    if before is not None and after is not None:
        raise MessagingInvalidRequestError(
            "before y after son mutuamente excluyentes."
        )

    if (
        not isinstance(limit, int)
        or isinstance(limit, bool)
        or limit < 1
        or limit > MAX_MESSAGE_PAGE_LIMIT
    ):
        raise MessagingInvalidRequestError(
            "limit fuera de rango."
        )

    before_cursor = None
    after_cursor = None

    if before is not None:
        before_cursor = decode_message_cursor(
            before,
            expected_conversation_id=conversation.pk,
        )

        if not message_cursor_anchor_exists(
            conversation_id=conversation.pk,
            sequence=before_cursor.sequence,
            message_id=before_cursor.message_id,
        ):
            raise InvalidCursorError(
                "Cursor inválido."
            )

    if after is not None:
        after_cursor = decode_message_cursor(
            after,
            expected_conversation_id=conversation.pk,
        )

        if not message_cursor_anchor_exists(
            conversation_id=conversation.pk,
            sequence=after_cursor.sequence,
            message_id=after_cursor.message_id,
        ):
            raise InvalidCursorError(
                "Cursor inválido."
            )

    raw_messages = list_message_models_page(
        conversation_id=conversation.pk,
        limit=limit,
        before_sequence=(
            before_cursor.sequence
            if before_cursor is not None
            else None
        ),
        after_sequence=(
            after_cursor.sequence
            if after_cursor is not None
            else None
        ),
    )

    has_more = len(raw_messages) > limit
    selected = raw_messages[:limit]

    # initial y before se consultan DESC para obtener los N
    # más próximos al borde, pero externamente siempre son ASC.
    if after_cursor is None:
        selected.reverse()

    provider = _provider_or_default(
        key_provider
    )

    items = tuple(
        MessagePageItem(
            message=_message_to_view(
                message=message,
                current_child=current_child,
                key_provider=provider,
            ),
            cursor=encode_message_cursor(
                conversation_id=conversation.pk,
                sequence=message.sequence,
                message_id=message.pk,
            ),
        )
        for message in selected
    )

    next_cursor = None

    if has_more and items:
        if after_cursor is not None:
            # Continuar hacia mensajes más nuevos.
            next_cursor = items[-1].cursor
        else:
            # Initial/before continúan hacia historial más viejo.
            next_cursor = items[0].cursor

    return MessagePage(
        results=items,
        next_cursor=next_cursor,
        has_more=has_more,
    )


def get_message_for_child(
    *,
    child,
    conversation_id,
    message_id,
    key_provider=None,
) -> MessageView:
    """
    Devuelve un MessageView exacto dentro del scope
    histórico del CHILD.

    No exige que la comunicación continúe habilitada.
    """

    current_child, conversation = (
        _get_scoped_conversation(
            child=child,
            conversation_id=conversation_id,
        )
    )

    message = get_message_model(
        conversation_id=conversation.pk,
        message_id=message_id,
    )

    if message is None:
        raise ConversationNotFoundError(
            "Recurso no disponible."
        )

    return _message_to_view(
        message=message,
        current_child=current_child,
        key_provider=_provider_or_default(
            key_provider
        ),
    )


def get_realtime_message_for_child(
    *,
    child,
    conversation_id,
    message_id,
    key_provider=None,
) -> MessagePageItem | None:
    """
    Prepara un Message para delivery realtime.

    A diferencia de la lectura histórica, exige autorización
    de comunicación ACTUAL y la evalúa dentro del global
    authorization gate.

    Retorna None si el Message ya no debe entregarse en
    realtime. El historial durable no se modifica.
    """

    with authorization_transaction():
        current_child, conversation = (
            _get_scoped_conversation(
                child=child,
                conversation_id=conversation_id,
            )
        )

        try:
            normalized_message_id = UUID(
                str(message_id)
            )
        except (
            TypeError,
            ValueError,
            AttributeError,
        ):
            return None

        message = get_message_model(
            conversation_id=conversation.pk,
            message_id=normalized_message_id,
        )

        if message is None:
            return None

        counterpart = _counterpart(
            conversation=conversation,
            child_id=current_child.pk,
        )

        authorization = current_communication_authorization(
            child_id=current_child.pk,
            counterpart_id=counterpart.pk,
        )

        if (
            authorization is None
            or authorization.conversation_type != "CHILD_CHILD"
            or authorization.authorization_type
            != "CONTACT_RELATIONSHIP"
        ):
            return None

        # El permiso efectivo debe corresponder al ContactPair
        # histórico de esta conversación.

        relationship_matches = (
            ContactRelationship.objects.filter(
                pk=authorization.relationship_id,
                pair_id=conversation.pair_id,
            ).exists()
        )

        if not relationship_matches:
            return None

        # El plaintext sólo se obtiene después de que la
        # autorización fresh haya sido admitida dentro del gate.
        view = _message_to_view(
            message=message,
            current_child=current_child,
            key_provider=_provider_or_default(
                key_provider
            ),
        )

        return MessagePageItem(
            message=view,
            cursor=encode_message_cursor(
                conversation_id=(
                    message.conversation_id
                ),
                sequence=message.sequence,
                message_id=message.pk,
            ),
        )


def get_conversation_page_for_child(
    *,
    child,
    cursor=None,
    limit=CONVERSATION_PAGE_SIZE,
) -> ConversationPage:
    """
    Inbox paginado mediante keyset.

    No representa un snapshot: si la actividad cambia entre
    requests, el cliente reconcilia por Conversation.id.
    """

    current_child = _get_current_child(
        child
    )

    if (
        not isinstance(limit, int)
        or isinstance(limit, bool)
        or limit < 1
        or limit > CONVERSATION_PAGE_SIZE
    ):
        raise MessagingInvalidRequestError(
            "limit fuera de rango."
        )

    position = None

    if cursor is not None:
        position = decode_conversation_cursor(
            cursor
        )

    raw_conversations = (
        list_conversation_models_page_for_child(
            child_id=current_child.pk,
            limit=limit,
            cursor_has_messages=(
                position.has_messages
                if position is not None
                else None
            ),
            cursor_sort_at=(
                position.sort_at
                if position is not None
                else None
            ),
            cursor_conversation_id=(
                position.conversation_id
                if position is not None
                else None
            ),
        )
    )

    has_more = (
        len(raw_conversations) > limit
    )

    selected = raw_conversations[:limit]

    views = tuple(
        _conversation_to_view(
            conversation=conversation,
            child=current_child,
            last_message_at=(
                conversation.last_message_at_value
            ),
        )
        for conversation in selected
    )

    next_cursor = None

    if has_more and selected:
        last = selected[-1]

        next_cursor = encode_conversation_cursor(
            has_messages=(
                last.has_messages_value
            ),
            sort_at=last.sort_at_value,
            conversation_id=last.pk,
        )

    return ConversationPage(
        results=views,
        next_cursor=next_cursor,
        has_more=has_more,
    )
