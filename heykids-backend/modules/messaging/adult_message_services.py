"""M4.5.17C2: envío y lectura internos CHILD_ADULT.

No exportar como endpoint antes de integrar permisos HTTP/WS. La compuerta
compartida serializa los cambios de tutela/contacto con el SEND.
"""
import uuid
from functools import partial

from modules.accounts.models import User, UserType
from modules.common.locking import authorization_transaction
from modules.messaging.authorization import current_communication_authorization
from modules.messaging.crypto import (
    EnvKeyProvider, decrypt_message_for_authorization,
    encrypt_message_for_authorization, unwrap_dek,
)
from modules.messaging.dto import MessageView
from modules.messaging.exceptions import (
    CommunicationUnavailableError, ConversationNotFoundError,
    ConversationScopeError, IdempotencyConflictError, MessagingInvalidRequestError,
    MessagingStateError,
)
from modules.messaging.models import Conversation, ConversationType, Message
from modules.messaging.realtime import dispatch_message_created
from modules.messaging.services import (
    SendMessageResult, _get_or_create_active_key,
)
from modules.messaging.validation import (
    normalize_client_message_id, normalize_message_body,
)
from django.db import transaction


_SOURCE_FIELDS = {
    'GUARDIAN_RELATIONSHIP': (2, 'guardian_relationship_id'),
    'ADULT_CONTACT_RELATIONSHIP': (3, 'adult_contact_relationship_id'),
}


def _participant(*, conversation, actor):
    if not isinstance(actor, User) or actor.pk is None:
        raise ConversationScopeError('Participante no autorizado.')
    if conversation.conversation_type != ConversationType.CHILD_ADULT:
        raise ConversationNotFoundError('Conversation no disponible.')
    if actor.pk not in (conversation.child_id, conversation.adult_id):
        raise ConversationNotFoundError('Conversation no disponible.')
    current = User.objects.filter(pk=actor.pk, is_active=True).first()
    expected = UserType.CHILD if actor.pk == conversation.child_id else UserType.ADULT
    if current is None or current.user_type != expected:
        raise ConversationScopeError('Participante no autorizado.')
    return current


def _get_conversation(conversation_id):
    try:
        return Conversation.objects.get(pk=uuid.UUID(str(conversation_id)),
                                        conversation_type=ConversationType.CHILD_ADULT)
    except (TypeError, ValueError, AttributeError, Conversation.DoesNotExist) as exc:
        raise ConversationNotFoundError('Conversation no disponible.') from exc


def _authorization(conversation):
    authorization = current_communication_authorization(
        child_id=conversation.child_id, counterpart_id=conversation.adult_id,
    )
    if (authorization is None
            or authorization.authorization_type not in _SOURCE_FIELDS
            or authorization.child_id != conversation.child_id
            or authorization.counterpart_id != conversation.adult_id):
        raise CommunicationUnavailableError('La comunicación no está disponible.')
    return authorization


def _decrypt(*, message, provider):
    key = message.conversation_key
    if key.conversation_id != message.conversation_id:
        raise MessagingStateError('ConversationKey histórica inconsistente.')
    dek = unwrap_dek(
        wrapped_dek=bytes(key.wrapped_dek), nonce=bytes(key.wrap_nonce),
        conversation_key_id=key.pk, conversation_id=key.conversation_id,
        key_version=key.version, kek_version=key.kek_version,
        key_provider=provider,
    )
    return decrypt_message_for_authorization(
        ciphertext=bytes(message.ciphertext), nonce=bytes(message.nonce),
        dek=dek, aad_version=message.aad_version,
        message_id=message.pk, conversation_id=message.conversation_id,
        sender_id=message.sender_id, client_message_id=message.client_message_id,
        conversation_key_id=message.conversation_key_id,
        authorization_relationship_id=message.authorization_relationship_id,
        guardian_relationship_id=message.guardian_relationship_id,
        adult_contact_relationship_id=message.adult_contact_relationship_id,
    )


def _idempotent(*, existing, conversation, body, provider):
    if existing.conversation_id != conversation.pk:
        raise IdempotencyConflictError('client_message_id ya fue utilizado para otro target.')
    if _decrypt(message=existing, provider=provider) != body:
        raise IdempotencyConflictError('client_message_id ya fue utilizado con otro contenido.')
    return SendMessageResult(message=existing, created=False)


def send_child_adult_message(*, conversation_id, sender, body,
                             client_message_id, key_provider=None, before_create=None):
    """SEND idempotente; para un adulto, el replay exige permiso actual de lectura.

    No mantener el advisory lock global durante esperas externas/Redis.
    """
    normalized_body = normalize_message_body(body)
    normalized_id = normalize_client_message_id(client_message_id)
    provider = key_provider if key_provider is not None else EnvKeyProvider()
    reference = _get_conversation(conversation_id)
    current_sender = _participant(conversation=reference, actor=sender)

    # La idempotencia tiene una compuerta propia para adultos: no se puede
    # recuperar plaintext histórico si ya perdieron la autorización.
    existing = Message.objects.filter(
        sender_id=current_sender.pk, client_message_id=normalized_id,
    ).select_related('conversation_key').first()
    if existing is not None:
        if current_sender.pk == reference.adult_id:
            with authorization_transaction():
                _authorization(reference)
                return _idempotent(existing=existing, conversation=reference,
                                   body=normalized_body, provider=provider)
        return _idempotent(existing=existing, conversation=reference,
                           body=normalized_body, provider=provider)

    if before_create is not None:
        before_create()

    with authorization_transaction():
        conversation = Conversation.objects.select_for_update().get(pk=reference.pk)
        current_sender = _participant(conversation=conversation, actor=sender)
        existing = Message.objects.filter(
            sender_id=current_sender.pk, client_message_id=normalized_id,
        ).select_related('conversation_key').first()
        if existing is not None:
            if current_sender.pk == conversation.adult_id:
                _authorization(conversation)
            return _idempotent(existing=existing, conversation=conversation,
                               body=normalized_body, provider=provider)

        permission = _authorization(conversation)
        version, relationship_field = _SOURCE_FIELDS[permission.authorization_type]
        key = _get_or_create_active_key(conversation=conversation, key_provider=provider)
        dek = unwrap_dek(
            wrapped_dek=bytes(key.wrapped_dek), nonce=bytes(key.wrap_nonce),
            conversation_key_id=key.pk, conversation_id=key.conversation_id,
            key_version=key.version, kek_version=key.kek_version,
            key_provider=provider,
        )
        message_id = uuid.uuid4()
        source = {relationship_field: permission.relationship_id}
        encrypted = encrypt_message_for_authorization(
            plaintext=normalized_body, dek=dek, aad_version=version,
            message_id=message_id, conversation_id=conversation.pk,
            sender_id=current_sender.pk, client_message_id=normalized_id,
            conversation_key_id=key.pk, **source,
        )
        message = Message.objects.create(
            id=message_id, conversation=conversation,
            sequence=conversation.next_message_sequence, sender=current_sender,
            client_message_id=normalized_id, conversation_key=key,
            aad_version=version, ciphertext=encrypted.ciphertext,
            nonce=encrypted.nonce, **source,
        )
        conversation.next_message_sequence += 1
        conversation.save(update_fields=['next_message_sequence'])
        counterpart_id = (conversation.adult_id if current_sender.pk == conversation.child_id
                          else conversation.child_id)
        transaction.on_commit(partial(
            dispatch_message_created, message_id=message.pk,
            conversation_id=conversation.pk, sender_id=current_sender.pk,
            recipient_id=counterpart_id,
        ), robust=True)
        return SendMessageResult(message=message, created=True)


def read_child_adult_messages(*, conversation_id, actor, key_provider=None, limit=50):
    """Últimos `limit` mensajes, orden cronológico.

    El menor conserva historial propio incluso tras la suspensión; el adulto
    necesita permiso actual. No equivale a habilitar supervisión parental.
    """
    reference = _get_conversation(conversation_id)
    current_actor = _participant(conversation=reference, actor=actor)
    if (not isinstance(limit, int) or isinstance(limit, bool)
            or not 1 <= limit <= 100):
        raise MessagingInvalidRequestError('limit fuera de rango.')
    provider = key_provider if key_provider is not None else EnvKeyProvider()

    # Adultos: gate + autorización + lectura en la misma transacción.
    def fetch():
        if current_actor.pk == reference.adult_id:
            _authorization(reference)
        rows = list(Message.objects.filter(conversation_id=reference.pk)
                    .select_related('conversation_key').order_by('-sequence')[:limit])
        return [MessageView(
            id=m.pk, conversation_id=m.conversation_id,
            sequence=m.sequence, body=_decrypt(message=m, provider=provider),
            sent_by_me=m.sender_id == current_actor.pk,
            client_message_id=m.client_message_id if m.sender_id == current_actor.pk else None,
            created_at=m.created_at,
        ) for m in reversed(rows)]

    if current_actor.pk == reference.adult_id:
        with authorization_transaction():
            return fetch()
    return fetch()


def get_child_adult_message_page(*, conversation_id, actor, before=None, after=None,
                                 limit=50, key_provider=None):
    """Historial CHILD_ADULT mediante cursor firmado y keyset.

    El menor puede recuperar su historial propio sin autorización de SEND.
    Para el adulto, la autorización y el descifrado ocurren dentro del gate.
    Los cursores identifican mensajes históricos reales de esta conversación.
    """
    from modules.messaging.exceptions import InvalidCursorError
    from modules.messaging.pagination import (
        MAX_MESSAGE_PAGE_LIMIT, MessagePage, MessagePageItem,
        decode_message_cursor, encode_message_cursor,
    )
    from modules.messaging.selectors import (
        list_message_models_page, message_cursor_anchor_exists,
    )

    reference = _get_conversation(conversation_id)
    current_actor = _participant(conversation=reference, actor=actor)

    if before is not None and after is not None:
        raise MessagingInvalidRequestError(
            'before y after son mutuamente excluyentes.'
        )
    if (not isinstance(limit, int) or isinstance(limit, bool)
            or not 1 <= limit <= MAX_MESSAGE_PAGE_LIMIT):
        raise MessagingInvalidRequestError('limit fuera de rango.')

    provider = key_provider if key_provider is not None else EnvKeyProvider()

    def fetch_page():
        # Autorizar antes de interpretar cursores o recuperar plaintext.
        if current_actor.pk == reference.adult_id:
            _authorization(reference)

        position = None
        token = before if before is not None else after
        if token is not None:
            position = decode_message_cursor(
                token, expected_conversation_id=reference.pk,
            )
            if not message_cursor_anchor_exists(
                conversation_id=reference.pk, sequence=position.sequence,
                message_id=position.message_id,
            ):
                raise InvalidCursorError('Cursor inválido.')

        raw = list_message_models_page(
            conversation_id=reference.pk, limit=limit,
            before_sequence=(position.sequence if before is not None else None),
            after_sequence=(position.sequence if after is not None else None),
        )
        has_more = len(raw) > limit
        selected = raw[:limit]
        if after is None:
            selected.reverse()

        items = tuple(
            MessagePageItem(
                message=MessageView(
                    id=message.pk, conversation_id=message.conversation_id,
                    sequence=message.sequence,
                    body=_decrypt(message=message, provider=provider),
                    sent_by_me=message.sender_id == current_actor.pk,
                    client_message_id=(message.client_message_id
                                       if message.sender_id == current_actor.pk else None),
                    created_at=message.created_at,
                ),
                cursor=encode_message_cursor(
                    conversation_id=reference.pk, sequence=message.sequence,
                    message_id=message.pk,
                ),
            )
            for message in selected
        )
        next_cursor = None
        if has_more and items:
            # after: próximos mensajes nuevos; initial/before: mensajes viejos.
            next_cursor = items[-1].cursor if after is not None else items[0].cursor
        return MessagePage(
            results=items, next_cursor=next_cursor, has_more=has_more,
        )

    if current_actor.pk == reference.adult_id:
        with authorization_transaction():
            return fetch_page()
    return fetch_page()
