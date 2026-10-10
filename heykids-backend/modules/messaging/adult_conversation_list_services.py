"""Inbox paginado de conversaciones CHILD_ADULT para el adulto participante.

El recurso histórico no autoriza lectura del adulto: cada entrada se incluye
sólo con autorización vigente del mismo par child/adult, evaluada dentro del
mismo gate que protege las operaciones de Messaging.
"""

from dataclasses import dataclass
from uuid import UUID

from django.core import signing
from django.db.models import Max, Q
from django.db.models.functions import Coalesce
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from modules.accounts.models import User, UserType
from modules.common.locking import authorization_transaction
from modules.messaging.adult_message_services import _authorization
from modules.messaging.exceptions import (
    CommunicationUnavailableError,
    ConversationScopeError,
    InvalidCursorError,
)
from modules.messaging.models import Conversation, ConversationType
from modules.messaging.pagination import ConversationPage


ADULT_CONVERSATION_PAGE_SIZE = 50
_CURSOR_VERSION = 1
_CURSOR_SALT = "heykids.messaging.adult-conversation-list.v1"


@dataclass(frozen=True)
class AdultConversationListItem:
    conversation_id: UUID
    child_id: UUID
    child_alias: str
    communication_enabled: bool
    created_at: object
    last_message_at: object | None


def _encode_cursor(*, adult_id, sort_at, conversation_id):
    return signing.dumps(
        {
            "v": _CURSOR_VERSION,
            "adult_id": str(adult_id),
            "sort_at": sort_at.isoformat(),
            "conversation_id": str(conversation_id),
        },
        salt=_CURSOR_SALT,
        serializer=signing.JSONSerializer,
        compress=False,
    )


def _decode_cursor(cursor, *, adult_id):
    if not isinstance(cursor, str) or not cursor:
        raise InvalidCursorError("Cursor inválido.")
    try:
        data = signing.loads(
            cursor, salt=_CURSOR_SALT, serializer=signing.JSONSerializer,
        )
        if not isinstance(data, dict) or set(data) != {
            "v", "adult_id", "sort_at", "conversation_id",
        }:
            raise ValueError
        if type(data["v"]) is not int or data["v"] != _CURSOR_VERSION:
            raise ValueError
        if data["adult_id"] != str(adult_id):
            raise ValueError
        if not isinstance(data["sort_at"], str):
            raise ValueError
        sort_at = parse_datetime(data["sort_at"])
        if sort_at is None or not timezone.is_aware(sort_at):
            raise ValueError
        conversation_id = UUID(data["conversation_id"])
        if str(conversation_id) != data["conversation_id"]:
            raise ValueError
    except (
        signing.BadSignature, TypeError, ValueError, AttributeError, KeyError,
    ) as exc:
        raise InvalidCursorError("Cursor inválido.") from exc
    return sort_at, conversation_id


def get_adult_conversation_page(*, adult, cursor=None):
    """Devuelve chats existentes y actualmente autorizados, sin plaintext.

    Keyset por última actividad y UUID; no es snapshot. Cambios de mensajes
    o permisos entre páginas se reconcilian en el cliente por conversation_id.
    """
    if not isinstance(adult, User) or adult.pk is None:
        raise ConversationScopeError("El actor no posee acceso a Messaging.")

    position = _decode_cursor(cursor, adult_id=adult.pk) if cursor else None

    with authorization_transaction():
        current_adult = User.objects.filter(
            pk=adult.pk, user_type=UserType.ADULT, is_active=True,
        ).first()
        if current_adult is None:
            raise ConversationScopeError("El actor no posee acceso a Messaging.")

        conversations = (
            Conversation.objects.filter(
                conversation_type=ConversationType.CHILD_ADULT,
                adult_id=current_adult.pk,
            ).select_related("child")
            .annotate(last_message_at_value=Max("messages__created_at"))
            .annotate(sort_at_value=Coalesce("last_message_at_value", "created_at"))
        )
        if position is not None:
            sort_at, conversation_id = position
            conversations = conversations.filter(
                Q(sort_at_value__lt=sort_at)
                | (Q(sort_at_value=sort_at) & Q(pk__lt=conversation_id))
            )
        conversations = conversations.order_by("-sort_at_value", "-pk")

        # No paginar antes de validar: un candidato revocado no debe ocupar
        # cupo ni provocar páginas artificialmente vacías.
        selected = []
        for conversation in conversations.iterator(chunk_size=100):
            try:
                _authorization(conversation)
            except CommunicationUnavailableError:
                continue
            selected.append(conversation)
            if len(selected) > ADULT_CONVERSATION_PAGE_SIZE:
                break

        has_more = len(selected) > ADULT_CONVERSATION_PAGE_SIZE
        selected = selected[:ADULT_CONVERSATION_PAGE_SIZE]
        results = tuple(
            AdultConversationListItem(
                conversation_id=conversation.pk,
                child_id=conversation.child_id,
                child_alias=conversation.child.alias,
                communication_enabled=True,
                created_at=conversation.created_at,
                last_message_at=conversation.last_message_at_value,
            )
            for conversation in selected
        )
        next_cursor = (
            _encode_cursor(
                adult_id=current_adult.pk,
                sort_at=selected[-1].sort_at_value,
                conversation_id=selected[-1].pk,
            ) if has_more and selected else None
        )
        return ConversationPage(
            results=results, next_cursor=next_cursor, has_more=has_more,
        )
