import uuid
from dataclasses import dataclass

from django.core.exceptions import ValidationError as DjangoValidationError

from modules.common.locking import authorization_transaction
from modules.contacts.models import ContactPair
from modules.contacts.services import (
    get_current_communication_relationship,
)
from modules.messaging.crypto import (
    EnvKeyProvider,
    decrypt_message,
    encrypt_message,
    generate_dek,
    unwrap_dek,
    wrap_dek,
)
from modules.messaging.exceptions import (
    CommunicationUnavailableError,
    ConversationNotFoundError,
    ConversationScopeError,
    IdempotencyConflictError,
    MessagingStateError,
)
from modules.messaging.models import (
    Conversation,
    ConversationKey,
    ConversationKeyStatus,
    Message,
)
from modules.messaging.validation import (
    normalize_client_message_id,
    normalize_message_body,
)


@dataclass(frozen=True)
class SendMessageResult:
    message: Message
    created: bool


def _provider_or_default(key_provider):
    if key_provider is not None:
        return key_provider

    return EnvKeyProvider()


def _get_scoped_conversation(
    *,
    conversation_id,
    sender,
) -> Conversation:
    if sender is None or sender.pk is None:
        raise ConversationScopeError(
            "El sender no pertenece a la Conversation."
        )

    try:
        conversation = (
            Conversation.objects
            .select_related("pair")
            .get(pk=conversation_id)
        )
    except (
        Conversation.DoesNotExist,
        DjangoValidationError,
        ValueError,
    ) as exc:
        raise ConversationNotFoundError(
            "Conversation no disponible."
        ) from exc

    pair = conversation.pair

    if sender.pk not in (
        pair.child_a_id,
        pair.child_b_id,
    ):
        raise ConversationScopeError(
            "El sender no pertenece a la Conversation."
        )

    return conversation


def _get_counterpart(*, pair, sender_id):
    if sender_id == pair.child_a_id:
        return pair.child_b

    if sender_id == pair.child_b_id:
        return pair.child_a

    raise ConversationScopeError(
        "El sender no pertenece al ContactPair."
    )


def _get_exact_active_key(
    *,
    conversation,
    lock: bool,
) -> ConversationKey:
    queryset = ConversationKey.objects.filter(
        conversation=conversation,
        status=ConversationKeyStatus.ACTIVE,
    ).order_by("pk")

    if lock:
        queryset = queryset.select_for_update()

    active_keys = list(queryset[:2])

    if len(active_keys) != 1:
        raise MessagingStateError(
            "La Conversation debe tener exactamente "
            "una ConversationKey ACTIVE."
        )

    return active_keys[0]


def _create_initial_conversation_key(
    *,
    conversation,
    key_provider,
) -> ConversationKey:
    key_id = uuid.uuid4()
    dek = generate_dek()

    wrapped = wrap_dek(
        dek=dek,
        conversation_key_id=key_id,
        conversation_id=conversation.pk,
        key_version=1,
        key_provider=key_provider,
    )

    return ConversationKey.objects.create(
        id=key_id,
        conversation=conversation,
        version=1,
        wrapped_dek=wrapped.wrapped_dek,
        wrap_nonce=wrapped.nonce,
        kek_version=wrapped.kek_version,
        status=ConversationKeyStatus.ACTIVE,
    )


def _decrypt_stored_message(
    *,
    message,
    key_provider,
) -> str:
    key = message.conversation_key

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
        client_message_id=message.client_message_id,
        conversation_key_id=message.conversation_key_id,
    )


def _find_idempotent_message(
    *,
    sender_id,
    client_message_id,
):
    return (
        Message.objects
        .select_related("conversation_key")
        .filter(
            sender_id=sender_id,
            client_message_id=client_message_id,
        )
        .first()
    )


def _resolve_idempotent_message(
    *,
    existing_message,
    requested_conversation_id,
    normalized_body,
    key_provider,
) -> SendMessageResult:
    if (
        existing_message.conversation_id
        != requested_conversation_id
    ):
        raise IdempotencyConflictError(
            "client_message_id ya fue utilizado "
            "para otro target."
        )

    stored_body = _decrypt_stored_message(
        message=existing_message,
        key_provider=key_provider,
    )

    if stored_body != normalized_body:
        raise IdempotencyConflictError(
            "client_message_id ya fue utilizado "
            "con otro contenido."
        )

    return SendMessageResult(
        message=existing_message,
        created=False,
    )


def resolve_conversation(
    *,
    child_a,
    child_b,
    key_provider=None,
) -> Conversation:
    """
    Resuelve de forma lazy la Conversation de dos menores que
    actualmente pueden comunicarse.

    La Conversation y su primera ConversationKey se crean dentro
    del mismo authorization_transaction.
    """

    provider = _provider_or_default(key_provider)

    with authorization_transaction():
        relationship = get_current_communication_relationship(
            child_a=child_a,
            child_b=child_b,
        )

        if relationship is None:
            raise CommunicationUnavailableError(
                "La comunicación no está disponible."
            )

        pair = (
            ContactPair.objects
            .select_for_update()
            .select_related(
                "child_a",
                "child_b",
            )
            .get(pk=relationship.pair_id)
        )

        try:
            conversation = (
                Conversation.objects
                .select_for_update()
                .get(pair=pair)
            )
            created = False
        except Conversation.DoesNotExist:
            conversation = Conversation.objects.create(
                pair=pair,
            )
            created = True

        if created:
            _create_initial_conversation_key(
                conversation=conversation,
                key_provider=provider,
            )
        else:
            _get_exact_active_key(
                conversation=conversation,
                lock=True,
            )

        return conversation


def send_message(
    *,
    conversation_id,
    sender,
    body,
    client_message_id,
    key_provider=None,
) -> SendMessageResult:
    """
    Crea un Message o resuelve un replay idempotente.

    Un replay idéntico puede resolverse incluso si posteriormente
    la comunicación fue bloqueada o revocada. Un mensaje nuevo
    siempre revalida autorización actual dentro del gate global.
    """

    normalized_body = normalize_message_body(body)
    normalized_client_message_id = (
        normalize_client_message_id(
            client_message_id
        )
    )
    provider = _provider_or_default(key_provider)

    # Scope antes de consultar idempotencia para no permitir
    # probing de mensajes pertenecientes a otra Conversation.
    initial_conversation = _get_scoped_conversation(
        conversation_id=conversation_id,
        sender=sender,
    )

    existing = _find_idempotent_message(
        sender_id=sender.pk,
        client_message_id=normalized_client_message_id,
    )

    if existing is not None:
        return _resolve_idempotent_message(
            existing_message=existing,
            requested_conversation_id=initial_conversation.pk,
            normalized_body=normalized_body,
            key_provider=provider,
        )

    with authorization_transaction():
        # Orden de locks M4:
        # authorization gate -> ContactPair -> Conversation
        # -> ConversationKey -> Message INSERT.

        pair = (
            ContactPair.objects
            .select_for_update()
            .select_related(
                "child_a",
                "child_b",
            )
            .get(pk=initial_conversation.pair_id)
        )

        if sender.pk not in (
            pair.child_a_id,
            pair.child_b_id,
        ):
            raise ConversationScopeError(
                "El sender no pertenece al ContactPair."
            )

        try:
            conversation = (
                Conversation.objects
                .select_for_update()
                .get(
                    pk=initial_conversation.pk,
                    pair=pair,
                )
            )
        except Conversation.DoesNotExist as exc:
            raise ConversationNotFoundError(
                "Conversation no disponible."
            ) from exc

        # Segunda comprobación de idempotencia dentro de la
        # frontera serializada. Es imprescindible para retries
        # concurrentes.
        existing = _find_idempotent_message(
            sender_id=sender.pk,
            client_message_id=(
                normalized_client_message_id
            ),
        )

        if existing is not None:
            return _resolve_idempotent_message(
                existing_message=existing,
                requested_conversation_id=conversation.pk,
                normalized_body=normalized_body,
                key_provider=provider,
            )

        counterpart = _get_counterpart(
            pair=pair,
            sender_id=sender.pk,
        )

        relationship = get_current_communication_relationship(
            child_a=sender,
            child_b=counterpart,
        )

        if (
            relationship is None
            or relationship.pair_id != pair.pk
        ):
            raise CommunicationUnavailableError(
                "La comunicación no está disponible."
            )

        key = _get_exact_active_key(
            conversation=conversation,
            lock=True,
        )

        dek = unwrap_dek(
            wrapped_dek=bytes(key.wrapped_dek),
            nonce=bytes(key.wrap_nonce),
            conversation_key_id=key.pk,
            conversation_id=conversation.pk,
            key_version=key.version,
            kek_version=key.kek_version,
            key_provider=provider,
        )

        sequence = conversation.next_message_sequence
        message_id = uuid.uuid4()

        encrypted = encrypt_message(
            plaintext=normalized_body,
            dek=dek,
            message_id=message_id,
            conversation_id=conversation.pk,
            sender_id=sender.pk,
            authorization_relationship_id=relationship.pk,
            client_message_id=(
                normalized_client_message_id
            ),
            conversation_key_id=key.pk,
        )

        message = Message.objects.create(
            id=message_id,
            conversation=conversation,
            sequence=sequence,
            sender=sender,
            authorization_relationship=relationship,
            client_message_id=(
                normalized_client_message_id
            ),
            conversation_key=key,
            ciphertext=encrypted.ciphertext,
            nonce=encrypted.nonce,
        )

        conversation.next_message_sequence = sequence + 1
        conversation.save(
            update_fields=[
                "next_message_sequence",
            ]
        )

        return SendMessageResult(
            message=message,
            created=True,
        )
