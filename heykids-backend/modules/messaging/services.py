import uuid
from dataclasses import dataclass
from functools import partial

from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction

from modules.accounts.models import User, UserType
from modules.common.locking import authorization_transaction
from modules.contacts.models import (
    ContactPair,
    ContactRelationship,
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
    MessageBlockedError,
    MessagingStateError,
    RelationshipNotFoundError,
)
from modules.messaging.models import (
    Conversation,
    ConversationKey,
    ConversationKeyStatus,
    Message,
)
from modules.messaging.realtime import (
    dispatch_message_created,
)
from modules.messaging.validation import (
    normalize_client_message_id,
    normalize_message_body,
)
from modules.messaging.authorization import (
    current_communication_authorization,
)

from modules.moderation.enums import (
    DeliveryDecision,
    PolicyScope,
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

@dataclass(frozen=True)
class ResolveConversationResult:
    conversation: Conversation
    created: bool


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


def _get_or_create_active_key(
    *,
    conversation,
    key_provider,
) -> ConversationKey:
    """
    Devuelve la única ConversationKey ACTIVE.

    Una Conversation nueva puede legítimamente no tener todavía
    ninguna clave. En ese único caso se materializa la versión 1.

    Si existen claves históricas pero ninguna ACTIVE, o si existe
    más de una ACTIVE, el estado es inconsistente y se falla
    cerrado.
    """

    keys = list(
        ConversationKey.objects
        .select_for_update()
        .filter(conversation=conversation)
        .order_by("version", "pk")
    )

    active_keys = [
        key
        for key in keys
        if key.status == ConversationKeyStatus.ACTIVE
    ]

    if len(active_keys) == 1:
        return active_keys[0]

    if len(active_keys) > 1:
        raise MessagingStateError(
            "La Conversation posee más de una "
            "ConversationKey ACTIVE."
        )

    if keys:
        raise MessagingStateError(
            "La Conversation posee claves históricas "
            "pero ninguna ConversationKey ACTIVE."
        )

    return _create_initial_conversation_key(
        conversation=conversation,
        key_provider=key_provider,
    )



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
    child,
    relationship_id,
) -> ResolveConversationResult:
    """
    Resuelve de forma lazy la Conversation asociada a una
    ContactRelationship propia.

    Semántica M4:

    - relationship inexistente o ajena -> not found
    - Conversation histórica propia existente -> se reutiliza,
      aunque la comunicación actual ya esté deshabilitada
    - si todavía no existe Conversation, exige autorización
      actual de comunicación dentro del authorization gate
    - resolver la Conversation no materializa claves criptográficas
    - la primera ConversationKey se crea durante el primer send válido
    """

    if (
        not isinstance(child, User)
        or child.pk is None
    ):
        raise RelationshipNotFoundError(
            "Recurso no disponible."
        )

    try:
        relationship_uuid = uuid.UUID(
            str(relationship_id)
        )
    except (
        TypeError,
        ValueError,
        AttributeError,
    ):
        raise RelationshipNotFoundError(
            "Recurso no disponible."
        ) from None

    # Lectura inicial sólo para localizar el ContactPair.
    # La autorización efectiva se revalida dentro del gate.
    reference = (
        ContactRelationship.objects
        .filter(pk=relationship_uuid)
        .values("pair_id")
        .first()
    )

    if reference is None:
        raise RelationshipNotFoundError(
            "Recurso no disponible."
        )

    with authorization_transaction():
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
                "El actor no posee acceso válido a Messaging."
            )

        try:
            pair = (
                ContactPair.objects
                .select_for_update()
                .select_related(
                    "child_a",
                    "child_b",
                )
                .get(
                    pk=reference["pair_id"],
                )
            )
        except ContactPair.DoesNotExist as exc:
            raise RelationshipNotFoundError(
                "Recurso no disponible."
            ) from exc

        if current_child.pk not in (
            pair.child_a_id,
            pair.child_b_id,
        ):
            raise RelationshipNotFoundError(
                "Recurso no disponible."
            )

        relationship_exists = (
            ContactRelationship.objects
            .filter(
                pk=relationship_uuid,
                pair=pair,
            )
            .exists()
        )

        if not relationship_exists:
            raise RelationshipNotFoundError(
                "Recurso no disponible."
            )

        try:
            conversation = (
                Conversation.objects
                .select_for_update()
                .get(pair=pair)
            )
        except Conversation.DoesNotExist:
            counterpart = _get_counterpart(
                pair=pair,
                sender_id=current_child.pk,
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
                raise CommunicationUnavailableError(
                    "La comunicación no está disponible."
                )

            current_relationship = (
                ContactRelationship.objects.filter(
                    pk=authorization.relationship_id,
                    pair=pair,
                ).first()
            )

            if current_relationship is None:
                raise CommunicationUnavailableError(
                    "La comunicación no está disponible."
                )

            conversation = Conversation.objects.create(
                pair=pair,
            )

            return ResolveConversationResult(
                conversation=conversation,
                created=True,
            )

        # Una Conversation existente representa historial propio.
        # No exigimos autorización actual para volver a resolverla.
        return ResolveConversationResult(
            conversation=conversation,
            created=False,
        )

def _resolve_moderation_send_replay(
    *,
    existing_decision,
    requested_conversation_id,
    normalized_body,
) -> SendMessageResult:
    """
    Resuelve una operación idempotente ya gobernada por M5.

    No vuelve a ejecutar la policy actual. El body se verifica
    contra el fingerprint histórico de la Decision.
    """

    try:
        replay = resolve_moderation_replay(
            existing_decision=existing_decision,
            requested_conversation_id=(
                requested_conversation_id
            ),
            normalized_body=normalized_body,
        )
    except ModerationIdempotencyConflictError as exc:
        # Conserva el contrato público/histórico de Messaging.
        raise IdempotencyConflictError(
            "client_message_id ya fue utilizado "
            "de forma incompatible."
        ) from exc

    decision = replay.decision

    if (
        decision.policy_scope
        != PolicyScope.CHILD_TO_CHILD
    ):
        raise ModerationStateError(
            "ModerationDecision posee un scope "
            "incompatible con CHILD_CHILD."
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
        or message.sender_id != decision.sender_id
        or message.client_message_id
        != decision.client_message_id
    ):
        raise ModerationStateError(
            "ModerationDecision y Message históricos "
            "son inconsistentes."
        )

    return SendMessageResult(
        message=message,
        created=False,
    )


def send_message(
    *,
    conversation_id,
    sender,
    body,
    client_message_id,
    key_provider=None,
    before_create=None,
) -> SendMessageResult:
    """
    Crea un Message o resuelve un replay idempotente.

    Desde M5, toda operación nueva CHILD_CHILD se evalúa antes
    de materializar ConversationKey o Message.

    Los Message históricos previos a M5 conservan el mecanismo
    de replay basado en descifrado. Las operaciones M5 utilizan
    ModerationDecision + fingerprint histórico.
    """

    normalized_body = normalize_message_body(body)
    normalized_client_message_id = (
        normalize_client_message_id(
            client_message_id
        )
    )
    provider = _provider_or_default(key_provider)

    # Scope antes de consultar idempotencia para impedir probing
    # de operaciones pertenecientes a otra Conversation.
    initial_conversation = _get_scoped_conversation(
        conversation_id=conversation_id,
        sender=sender,
    )

    # M5: Decision es la fuente idempotente primaria.
    existing_decision = find_moderation_decision(
        sender_id=sender.pk,
        client_message_id=(
            normalized_client_message_id
        ),
    )

    if existing_decision is not None:
        return _resolve_moderation_send_replay(
            existing_decision=existing_decision,
            requested_conversation_id=(
                initial_conversation.pk
            ),
            normalized_body=normalized_body,
        )

    # Compatibilidad con Message históricos previos a M5.
    existing = _find_idempotent_message(
        sender_id=sender.pk,
        client_message_id=(
            normalized_client_message_id
        ),
    )

    if existing is not None:
        return _resolve_idempotent_message(
            existing_message=existing,
            requested_conversation_id=(
                initial_conversation.pk
            ),
            normalized_body=normalized_body,
            key_provider=provider,
        )

    # Admission control operacional únicamente para una
    # operación aparentemente nueva.
    #
    # Sigue ejecutándose fuera del authorization gate porque
    # puede depender de Redis.
    if before_create is not None:
        before_create()

    blocked = False
    send_result = None

    with authorization_transaction():
        # Orden:
        # authorization gate -> ContactPair -> Conversation
        # -> Moderation -> ConversationKey -> Message.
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

        # Segunda comprobación M5 dentro de la frontera
        # serializada.
        existing_decision = find_moderation_decision(
            sender_id=sender.pk,
            client_message_id=(
                normalized_client_message_id
            ),
        )

        if existing_decision is not None:
            return _resolve_moderation_send_replay(
                existing_decision=existing_decision,
                requested_conversation_id=conversation.pk,
                normalized_body=normalized_body,
            )

        # Compatibilidad con retries históricos pre-M5.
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

        authorization = current_communication_authorization(
            child_id=sender.pk,
            counterpart_id=counterpart.pk,
        )

        if (
            authorization is None
            or authorization.conversation_type
            != "CHILD_CHILD"
            or authorization.authorization_type
            != "CONTACT_RELATIONSHIP"
        ):
            raise CommunicationUnavailableError(
                "La comunicación no está disponible."
            )

        relationship = ContactRelationship.objects.filter(
            pk=authorization.relationship_id,
            pair=pair,
        ).first()

        if relationship is None:
            raise CommunicationUnavailableError(
                "La comunicación no está disponible."
            )

        evaluation = evaluate_message(
            normalized_body=normalized_body,
            policy_scope=PolicyScope.CHILD_TO_CHILD,
        )

        if (
            evaluation.delivery_decision
            == DeliveryDecision.BLOCK
        ):
            # Debe persistirse y COMMIT antes de convertirlo
            # en la excepción pública message_blocked.
            moderation_result = persist_moderation_decision(
                conversation=conversation,
                sender=sender,
                client_message_id=(
                    normalized_client_message_id
                ),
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
            # Sólo los mensajes admitidos materializan key,
            # cifrado, Message y sequence.
            key = _get_or_create_active_key(
                conversation=conversation,
                key_provider=provider,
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

            sequence = (
                conversation.next_message_sequence
            )
            message_id = uuid.uuid4()

            encrypted = encrypt_message(
                plaintext=normalized_body,
                dek=dek,
                message_id=message_id,
                conversation_id=conversation.pk,
                sender_id=sender.pk,
                authorization_relationship_id=(
                    relationship.pk
                ),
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
                authorization_relationship=(
                    relationship
                ),
                client_message_id=(
                    normalized_client_message_id
                ),
                conversation_key=key,
                ciphertext=encrypted.ciphertext,
                nonce=encrypted.nonce,
            )

            # Message y Decision quedan bajo la misma
            # authorization_transaction().
            moderation_result = persist_moderation_decision(
                conversation=conversation,
                sender=sender,
                client_message_id=(
                    normalized_client_message_id
                ),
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

            conversation.next_message_sequence = (
                sequence + 1
            )
            conversation.save(
                update_fields=[
                    "next_message_sequence",
                ]
            )

            transaction.on_commit(
                partial(
                    dispatch_message_created,
                    message_id=message.pk,
                    conversation_id=conversation.pk,
                    sender_id=sender.pk,
                    recipient_id=counterpart.pk,
                ),
                robust=True,
            )

            send_result = SendMessageResult(
                message=message,
                created=True,
            )

    # BLOCK nuevo: la Decision ya está committed.
    if blocked:
        raise MessageBlockedError(
            "El mensaje fue bloqueado por Moderation."
        )

    if send_result is None:
        raise ModerationStateError(
            "SEND CHILD_CHILD finalizó sin resultado."
        )

    return send_result
