
"""M4.5 — Lectura supervisada de conversaciones.

Un tutor PRIMARY o SECONDARY vigente puede consultar el historial de
las conversaciones del menor sobre el cual conserva autoridad.

La supervisión:
- No concede autorización para enviar mensajes.
- No convierte al tutor en participante de las conversaciones.
- No exige que el menor conserve elegibilidad para comunicarse.
- No concede permisos a adultos autorizados que no sean tutores.
- No concede acceso histórico después de perder la tutela.

Autorización, recuperación de contenido y auditoría se ejecutan dentro
de la compuerta transaccional compartida con Families y Messaging.
"""

import uuid
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from django.db.models import (
    DateTimeField,
    Exists,
    F,
    Max,
    OuterRef,
    Q,
)
from django.db.models.functions import Coalesce

from modules.accounts.models import User, UserType
from modules.audit.services import record_audit_event
from modules.families.authorization import family_authorization_transaction
from modules.families.models import (
    Family,
    FamilyMembership,
    FamilyStatus,
    GuardianRelationship,
    GuardianRole,
    MembershipStatus,
    RelationshipStatus,
)
from modules.families.selectors import get_child_for_guardian

from modules.messaging.adult_message_services import _decrypt
from modules.messaging.crypto import EnvKeyProvider
from modules.messaging.exceptions import (
    ConversationNotFoundError,
    ConversationScopeError,
    InvalidCursorError,
    MessagingInvalidRequestError,
    MessagingStateError,
)
from modules.messaging.models import (
    Conversation,
    ConversationType,
    Message,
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
    get_last_message_at,
    list_message_models_page,
    message_cursor_anchor_exists,
)


@dataclass(frozen=True)
class SupervisedConversationView:
    id: UUID
    conversation_type: str
    counterpart_alias: str
    created_at: datetime
    last_message_at: datetime | None


@dataclass(frozen=True)
class SupervisedMessageView:
    id: UUID
    conversation_id: UUID
    sequence: int
    sender_id: UUID
    body: str
    created_at: datetime


def _normalize_uuid(value):
    try:
        return UUID(str(value))
    except (TypeError, ValueError, AttributeError) as exc:
        raise ConversationNotFoundError(
            "Recurso no disponible."
        ) from exc


def _get_supervision_scope(*, guardian, child_id):
    """Resuelve la tutela vigente sobre un menor específico.

    La pertenencia a una familia no concede supervisión.

    La consulta falla cerrada si el menor presenta más de una
    familia activa o si la relación de tutela no está vigente.

    No exige un segundo tutor: un PRIMARY o SECONDARY remanente
    conserva sus permisos de supervisión mientras su propia
    relación permanezca válida.
    """

    if not isinstance(guardian, User) or guardian.pk is None:
        raise ConversationScopeError(
            "El actor no posee acceso a supervisión."
        )

    current_guardian = User.objects.filter(
        pk=guardian.pk,
        user_type=UserType.ADULT,
        is_active=True,
    ).first()

    if current_guardian is None:
        raise ConversationScopeError(
            "El actor no posee acceso a supervisión."
        )

    normalized_child_id = _normalize_uuid(child_id)

    family_ids = list(
        FamilyMembership.objects.filter(
            user_id=normalized_child_id,
            user__user_type=UserType.CHILD,
            user__is_active=True,
            status=MembershipStatus.ACTIVE,
            family__status=FamilyStatus.ACTIVE,
        )
        .values_list("family_id", flat=True)
        .distinct()[:2]
    )

    if len(family_ids) != 1:
        raise ConversationNotFoundError(
            "Recurso no disponible."
        )

    family = Family.objects.filter(
        pk=family_ids[0],
        status=FamilyStatus.ACTIVE,
    ).first()

    if family is None:
        raise ConversationNotFoundError(
            "Recurso no disponible."
        )

    child = get_child_for_guardian(
        family=family,
        child_id=normalized_child_id,
        guardian=current_guardian,
    )

    if child is None:
        raise ConversationNotFoundError(
            "Recurso no disponible."
        )

    valid_guardianships = list(
        GuardianRelationship.objects.filter(
            family=family,
            child=child,
            guardian=current_guardian,
            status=RelationshipStatus.ACTIVE,
            role__in=(
                GuardianRole.PRIMARY,
                GuardianRole.SECONDARY,
            ),
        ).values_list("pk", flat=True)[:2]
    )

    if len(valid_guardianships) != 1:
        raise ConversationNotFoundError(
            "Recurso no disponible."
        )

    return child


def _scoped_conversations(child_id):
    """Conjunto histórico de conversaciones del menor."""

    return (
        Conversation.objects.filter(
            Q(
                conversation_type=ConversationType.CHILD_CHILD,
                pair__child_a_id=child_id,
            )
            | Q(
                conversation_type=ConversationType.CHILD_CHILD,
                pair__child_b_id=child_id,
            )
            | Q(
                conversation_type=ConversationType.CHILD_ADULT,
                child_id=child_id,
            )
        )
        .select_related(
            "pair",
            "pair__child_a",
            "pair__child_b",
            "adult",
        )
    )


def _get_scoped_conversation(*, child_id, conversation_id):
    normalized_id = _normalize_uuid(conversation_id)

    conversation = _scoped_conversations(child_id).filter(
        pk=normalized_id,
    ).first()

    if conversation is None:
        raise ConversationNotFoundError(
            "Recurso no disponible."
        )

    return conversation


def _counterpart(*, conversation, child_id):
    """Resuelve la contraparte sin conceder permisos sobre ella."""

    if conversation.conversation_type == ConversationType.CHILD_ADULT:
        if (
            conversation.child_id != child_id
            or conversation.adult is None
        ):
            raise MessagingStateError(
                "Conversation con participantes inconsistentes."
            )

        return conversation.adult

    if conversation.conversation_type == ConversationType.CHILD_CHILD:
        pair = conversation.pair

        if pair is None:
            raise MessagingStateError(
                "Conversation sin ContactPair."
            )

        if pair.child_a_id == child_id:
            return pair.child_b

        if pair.child_b_id == child_id:
            return pair.child_a

    raise MessagingStateError(
        "Conversation fuera del alcance del menor."
    )


def _conversation_to_view(*, conversation, child_id, last_message_at):
    counterpart = _counterpart(
        conversation=conversation,
        child_id=child_id,
    )

    return SupervisedConversationView(
        id=conversation.pk,
        conversation_type=conversation.conversation_type,
        counterpart_alias=counterpart.alias,
        created_at=conversation.created_at,
        last_message_at=last_message_at,
    )


def _audit_read(
    *,
    guardian,
    child,
    event_type,
    resource_type,
    resource_id,
):
    """Registra una consulta autorizada sin almacenar plaintext.

    No se guardan cuerpos, cursores, material criptográfico
    ni identificadores de mensajes individuales.
    """

    record_audit_event(
        operation_id=uuid.uuid4(),
        actor_id=guardian.pk,
        child_id=child.pk,
        event_type=event_type,
        resource_type=resource_type,
        resource_id=resource_id,
        metadata={},
    )


def get_supervised_conversation(
    *,
    guardian,
    child_id,
    conversation_id,
):
    """Obtiene los metadatos de una conversación supervisada."""

    with family_authorization_transaction():
        child = _get_supervision_scope(
            guardian=guardian,
            child_id=child_id,
        )

        conversation = _get_scoped_conversation(
            child_id=child.pk,
            conversation_id=conversation_id,
        )

        result = _conversation_to_view(
            conversation=conversation,
            child_id=child.pk,
            last_message_at=get_last_message_at(
                conversation_id=conversation.pk,
            ),
        )

        _audit_read(
            guardian=guardian,
            child=child,
            event_type="SUPERVISION_CONVERSATION_READ",
            resource_type="CONVERSATION",
            resource_id=conversation.pk,
        )

        return result


def get_supervised_conversation_page(
    *,
    guardian,
    child_id,
    cursor=None,
    limit=CONVERSATION_PAGE_SIZE,
):
    """Lista conversaciones históricas mediante paginación keyset."""

    with family_authorization_transaction():
        child = _get_supervision_scope(
            guardian=guardian,
            child_id=child_id,
        )

        if (
            not isinstance(limit, int)
            or isinstance(limit, bool)
            or not 1 <= limit <= CONVERSATION_PAGE_SIZE
        ):
            raise MessagingInvalidRequestError(
                "limit fuera de rango."
            )

        position = (
            decode_conversation_cursor(cursor)
            if cursor is not None
            else None
        )

        if position is not None:
            anchor_exists = _scoped_conversations(
                child.pk
            ).filter(
                pk=position.conversation_id,
            ).exists()

            if not anchor_exists:
                raise InvalidCursorError(
                    "Cursor inválido."
                )

        message_exists = Message.objects.filter(
            conversation_id=OuterRef("pk"),
        )

        queryset = (
            _scoped_conversations(child.pk)
            .annotate(
                last_message_at_value=Max(
                    "messages__created_at"
                ),
                has_messages_value=Exists(
                    message_exists
                ),
            )
            .annotate(
                sort_at_value=Coalesce(
                    "last_message_at_value",
                    "created_at",
                    output_field=DateTimeField(),
                )
            )
        )

        if position is not None:
            if position.has_messages:
                queryset = queryset.filter(
                    Q(has_messages_value=False)
                    | Q(
                        has_messages_value=True,
                        sort_at_value__lt=position.sort_at,
                    )
                    | Q(
                        has_messages_value=True,
                        sort_at_value=position.sort_at,
                        pk__lt=position.conversation_id,
                    )
                )
            else:
                queryset = queryset.filter(
                    Q(
                        has_messages_value=False,
                        sort_at_value__lt=position.sort_at,
                    )
                    | Q(
                        has_messages_value=False,
                        sort_at_value=position.sort_at,
                        pk__lt=position.conversation_id,
                    )
                )

        raw = list(
            queryset.order_by(
                F("has_messages_value").desc(),
                F("sort_at_value").desc(),
                F("id").desc(),
            )[: limit + 1]
        )

        has_more = len(raw) > limit
        selected = raw[:limit]

        results = tuple(
            _conversation_to_view(
                conversation=conversation,
                child_id=child.pk,
                last_message_at=conversation.last_message_at_value,
            )
            for conversation in selected
        )

        next_cursor = None

        if has_more and selected:
            last = selected[-1]

            next_cursor = encode_conversation_cursor(
                has_messages=last.has_messages_value,
                sort_at=last.sort_at_value,
                conversation_id=last.pk,
            )

        _audit_read(
            guardian=guardian,
            child=child,
            event_type="SUPERVISION_CONVERSATIONS_LISTED",
            resource_type="CHILD",
            resource_id=child.pk,
        )

        return ConversationPage(
            results=results,
            next_cursor=next_cursor,
            has_more=has_more,
        )


def get_supervised_message_page(
    *,
    guardian,
    child_id,
    conversation_id,
    before=None,
    after=None,
    limit=DEFAULT_MESSAGE_PAGE_LIMIT,
    key_provider=None,
):
    """Obtiene mensajes históricos mediante supervisión parental.

    No exige autorización actual de comunicación con la contraparte.

    Cada mensaje se descifra utilizando su propia versión histórica
    de AAD y su referencia original de autorización.
    """

    with family_authorization_transaction():
        child = _get_supervision_scope(
            guardian=guardian,
            child_id=child_id,
        )

        conversation = _get_scoped_conversation(
            child_id=child.pk,
            conversation_id=conversation_id,
        )

        if before is not None and after is not None:
            raise MessagingInvalidRequestError(
                "before y after son mutuamente excluyentes."
            )

        if (
            not isinstance(limit, int)
            or isinstance(limit, bool)
            or not 1 <= limit <= MAX_MESSAGE_PAGE_LIMIT
        ):
            raise MessagingInvalidRequestError(
                "limit fuera de rango."
            )

        token = before if before is not None else after

        position = None

        if token is not None:
            position = decode_message_cursor(
                token,
                expected_conversation_id=conversation.pk,
            )

            if not message_cursor_anchor_exists(
                conversation_id=conversation.pk,
                sequence=position.sequence,
                message_id=position.message_id,
            ):
                raise InvalidCursorError(
                    "Cursor inválido."
                )

        raw = list_message_models_page(
            conversation_id=conversation.pk,
            limit=limit,
            before_sequence=(
                position.sequence
                if before is not None
                else None
            ),
            after_sequence=(
                position.sequence
                if after is not None
                else None
            ),
        )

        has_more = len(raw) > limit
        selected = raw[:limit]

        if after is None:
            selected.reverse()

        provider = (
            key_provider
            if key_provider is not None
            else EnvKeyProvider()
        )

        items = tuple(
            MessagePageItem(
                message=SupervisedMessageView(
                    id=message.pk,
                    conversation_id=message.conversation_id,
                    sequence=message.sequence,
                    sender_id=message.sender_id,
                    body=_decrypt(
                        message=message,
                        provider=provider,
                    ),
                    created_at=message.created_at,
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
            next_cursor = (
                items[-1].cursor
                if after is not None
                else items[0].cursor
            )

        _audit_read(
            guardian=guardian,
            child=child,
            event_type="SUPERVISION_MESSAGES_READ",
            resource_type="CONVERSATION",
            resource_id=conversation.pk,
        )

        return MessagePage(
            results=items,
            next_cursor=next_cursor,
            has_more=has_more,
        )