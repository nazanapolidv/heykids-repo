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
    ConversationScopeError, IdempotencyConflictError, MessageBlockedError,
    MessagingInvalidRequestError, MessagingStateError,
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

from modules.moderation.enums import (
    DeliveryDecision, PolicyScope,
)
from modules.moderation.exceptions import (
    ModerationIdempotencyConflictError,
    ModerationStateError,
)
from modules.moderation.rules import evaluate_message
from modules.alerts.capture_integration import try_capture_audience_for_new_decision
from modules.alerts.integration import (
    schedule_alerts_and_risk_after_commit as schedule_risk_after_commit,
)

from modules.moderation.services import (
    find_moderation_decision,
    persist_moderation_decision,
    resolve_moderation_replay,
)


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


def _moderation_policy_scope(
    *,
    conversation,
    sender,
    permission,
):
    is_child_sender = (
        sender.pk == conversation.child_id
    )

    if (
        permission.authorization_type
        == "GUARDIAN_RELATIONSHIP"
    ):
        if is_child_sender:
            return PolicyScope.CHILD_TO_GUARDIAN

        return PolicyScope.GUARDIAN_TO_CHILD

    if (
        permission.authorization_type
        == "ADULT_CONTACT_RELATIONSHIP"
    ):
        if is_child_sender:
            return (
                PolicyScope.CHILD_TO_AUTHORIZED_ADULT
            )

        return (
            PolicyScope.AUTHORIZED_ADULT_TO_CHILD
        )

    raise ModerationStateError(
        "La autorización CHILD_ADULT no puede "
        "derivarse a un PolicyScope de Moderation."
    )


def _resolve_moderation_replay(
    *,
    existing_decision,
    conversation,
    normalized_body,
):
    """
    Replay M5 CHILD_ADULT.

    La autorización actual de un sender ADULT se comprueba
    en el caller antes de entrar aquí. El scope histórico no
    necesita coincidir con el tipo de autorización vigente.
    """

    try:
        replay = resolve_moderation_replay(
            existing_decision=existing_decision,
            requested_conversation_id=conversation.pk,
            normalized_body=normalized_body,
        )
    except ModerationIdempotencyConflictError as exc:
        raise IdempotencyConflictError(
            "client_message_id ya fue utilizado "
            "de forma incompatible."
        ) from exc

    decision = replay.decision

    if decision.sender_id == conversation.child_id:
        valid_scopes = {
            PolicyScope.CHILD_TO_GUARDIAN,
            PolicyScope.CHILD_TO_AUTHORIZED_ADULT,
        }
    elif decision.sender_id == conversation.adult_id:
        valid_scopes = {
            PolicyScope.GUARDIAN_TO_CHILD,
            PolicyScope.AUTHORIZED_ADULT_TO_CHILD,
        }
    else:
        raise ModerationStateError(
            "ModerationDecision posee un sender "
            "incompatible con CHILD_ADULT."
        )

    if decision.policy_scope not in valid_scopes:
        raise ModerationStateError(
            "ModerationDecision posee un scope "
            "incompatible con la dirección CHILD_ADULT."
        )

    if (
        decision.delivery_decision
        == DeliveryDecision.BLOCK
    ):
        if decision.message_id is not None:
            raise ModerationStateError(
                "Una ModerationDecision BLOCK no puede "
                "referenciar un Message."
            )

        if Message.objects.filter(
            sender_id=decision.sender_id,
            client_message_id=(
                decision.client_message_id
            ),
        ).exists():
            raise ModerationStateError(
                "Una ModerationDecision BLOCK posee un "
                "Message durable incompatible."
            )

        raise MessageBlockedError(
            "El mensaje fue bloqueado por Moderation."
        )

    if decision.delivery_decision not in {
        DeliveryDecision.ALLOW,
        DeliveryDecision.ALLOW_WITH_FLAG,
    }:
        raise ModerationStateError(
            "ModerationDecision posee una decisión "
            "de entrega inválida."
        )

    message = decision.message

    if message is None:
        raise ModerationStateError(
            "ModerationDecision admitida no posee Message."
        )

    if (
        message.conversation_id
        != decision.conversation_id
        or message.sender_id
        != decision.sender_id
        or message.client_message_id
        != decision.client_message_id
    ):
        raise ModerationStateError(
            "ModerationDecision y Message históricos "
            "son inconsistentes."
        )

    durable_message_id = (
        Message.objects
        .filter(
            sender_id=decision.sender_id,
            client_message_id=(
                decision.client_message_id
            ),
        )
        .values_list("pk", flat=True)
        .first()
    )

    if durable_message_id != message.pk:
        raise ModerationStateError(
            "ModerationDecision no coincide con el "
            "Message durable de la operación."
        )

    return SendMessageResult(
        message=message,
        created=False,
    )


def send_child_adult_message(
    *,
    conversation_id,
    sender,
    body,
    client_message_id,
    key_provider=None,
    before_create=None,
):
    """
    SEND idempotente CHILD_ADULT con Moderation M5.

    Un ADULT necesita permiso actual también para recuperar
    un replay histórico. El CHILD conserva el comportamiento
    histórico de replay propio.

    No mantener el advisory lock global durante esperas
    externas/Redis.
    """

    normalized_body = normalize_message_body(body)
    normalized_id = normalize_client_message_id(
        client_message_id
    )

    provider = (
        key_provider
        if key_provider is not None
        else EnvKeyProvider()
    )

    reference = _get_conversation(
        conversation_id
    )

    current_sender = _participant(
        conversation=reference,
        actor=sender,
    )

    # M5: la Decision es la fuente idempotente primaria.
    existing_decision = find_moderation_decision(
        sender_id=current_sender.pk,
        client_message_id=normalized_id,
    )

    if existing_decision is not None:
        if (
            current_sender.pk
            == reference.adult_id
        ):
            # Igual que M4.5: un adulto revocado no puede
            # recuperar información histórica mediante SEND.
            with authorization_transaction():
                _authorization(reference)

                return _resolve_moderation_replay(
                    existing_decision=(
                        existing_decision
                    ),
                    conversation=reference,
                    normalized_body=normalized_body,
                )

        return _resolve_moderation_replay(
            existing_decision=existing_decision,
            conversation=reference,
            normalized_body=normalized_body,
        )

    # Compatibilidad con Message históricos pre-M5.
    existing = (
        Message.objects
        .filter(
            sender_id=current_sender.pk,
            client_message_id=normalized_id,
        )
        .select_related(
            "conversation_key"
        )
        .first()
    )

    if existing is not None:
        if (
            current_sender.pk
            == reference.adult_id
        ):
            with authorization_transaction():
                _authorization(reference)

                return _idempotent(
                    existing=existing,
                    conversation=reference,
                    body=normalized_body,
                    provider=provider,
                )

        return _idempotent(
            existing=existing,
            conversation=reference,
            body=normalized_body,
            provider=provider,
        )

    if before_create is not None:
        before_create()

    blocked = False
    send_result = None

    with authorization_transaction():
        conversation = (
            Conversation.objects
            .select_for_update()
            .get(pk=reference.pk)
        )

        current_sender = _participant(
            conversation=conversation,
            actor=sender,
        )

        # Segunda comprobación de Decision dentro de
        # la frontera serializada.
        existing_decision = find_moderation_decision(
            sender_id=current_sender.pk,
            client_message_id=normalized_id,
        )

        if existing_decision is not None:
            if (
                current_sender.pk
                == conversation.adult_id
            ):
                _authorization(conversation)

            return _resolve_moderation_replay(
                existing_decision=(
                    existing_decision
                ),
                conversation=conversation,
                normalized_body=normalized_body,
            )

        # Retry histórico pre-M5.
        existing = (
            Message.objects
            .filter(
                sender_id=current_sender.pk,
                client_message_id=normalized_id,
            )
            .select_related(
                "conversation_key"
            )
            .first()
        )

        if existing is not None:
            if (
                current_sender.pk
                == conversation.adult_id
            ):
                _authorization(conversation)

            return _idempotent(
                existing=existing,
                conversation=conversation,
                body=normalized_body,
                provider=provider,
            )

        permission = _authorization(
            conversation
        )

        policy_scope = _moderation_policy_scope(
            conversation=conversation,
            sender=current_sender,
            permission=permission,
        )

        evaluation = evaluate_message(
            normalized_body=normalized_body,
            policy_scope=policy_scope,
        )

        if (
            evaluation.delivery_decision
            == DeliveryDecision.BLOCK
        ):
            moderation_result = persist_moderation_decision(
                conversation=conversation,
                sender=current_sender,
                client_message_id=normalized_id,
                normalized_body=normalized_body,
                evaluation=evaluation,
            )

            if moderation_result.created:
                try_capture_audience_for_new_decision(
                    decision_id=moderation_result.decision.pk,
                )
                schedule_risk_after_commit(
                    decision_id=(
                        moderation_result
                        .decision.pk
                    ),
                )

            blocked = True

        else:
            version, relationship_field = (
                _SOURCE_FIELDS[
                    permission.authorization_type
                ]
            )

            key = _get_or_create_active_key(
                conversation=conversation,
                key_provider=provider,
            )

            dek = unwrap_dek(
                wrapped_dek=bytes(
                    key.wrapped_dek
                ),
                nonce=bytes(
                    key.wrap_nonce
                ),
                conversation_key_id=key.pk,
                conversation_id=key.conversation_id,
                key_version=key.version,
                kek_version=key.kek_version,
                key_provider=provider,
            )

            message_id = uuid.uuid4()

            source = {
                relationship_field: (
                    permission.relationship_id
                )
            }

            encrypted = (
                encrypt_message_for_authorization(
                    plaintext=normalized_body,
                    dek=dek,
                    aad_version=version,
                    message_id=message_id,
                    conversation_id=conversation.pk,
                    sender_id=current_sender.pk,
                    client_message_id=normalized_id,
                    conversation_key_id=key.pk,
                    **source,
                )
            )

            message = Message.objects.create(
                id=message_id,
                conversation=conversation,
                sequence=(
                    conversation
                    .next_message_sequence
                ),
                sender=current_sender,
                client_message_id=normalized_id,
                conversation_key=key,
                aad_version=version,
                ciphertext=encrypted.ciphertext,
                nonce=encrypted.nonce,
                **source,
            )

            # Message + Decision + Signals comparten
            # authorization_transaction().
            moderation_result = persist_moderation_decision(
                conversation=conversation,
                sender=current_sender,
                client_message_id=normalized_id,
                normalized_body=normalized_body,
                evaluation=evaluation,
                message=message,
            )

            if moderation_result.created:
                try_capture_audience_for_new_decision(
                    decision_id=moderation_result.decision.pk,
                )
                schedule_risk_after_commit(
                    decision_id=(
                        moderation_result
                        .decision.pk
                    ),
                )

            conversation.next_message_sequence += 1
            conversation.save(
                update_fields=[
                    "next_message_sequence"
                ]
            )

            counterpart_id = (
                conversation.adult_id
                if (
                    current_sender.pk
                    == conversation.child_id
                )
                else conversation.child_id
            )

            transaction.on_commit(
                partial(
                    dispatch_message_created,
                    message_id=message.pk,
                    conversation_id=conversation.pk,
                    sender_id=current_sender.pk,
                    recipient_id=counterpart_id,
                ),
                robust=True,
            )

            send_result = SendMessageResult(
                message=message,
                created=True,
            )

    # No levantar dentro de authorization_transaction():
    # la Decision BLOCK debe quedar committed.
    if blocked:
        raise MessageBlockedError(
            "El mensaje fue bloqueado por Moderation."
        )

    if send_result is None:
        raise ModerationStateError(
            "SEND CHILD_ADULT finalizó sin resultado."
        )

    return send_result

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
