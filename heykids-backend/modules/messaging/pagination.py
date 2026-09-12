from dataclasses import dataclass
from uuid import UUID

from django.core import signing

from modules.messaging.dto import MessageView
from modules.messaging.exceptions import InvalidCursorError


MESSAGE_CURSOR_VERSION = 1
MESSAGE_CURSOR_SALT = "heykids.messaging.message-cursor.v1"

DEFAULT_MESSAGE_PAGE_LIMIT = 50
MAX_MESSAGE_PAGE_LIMIT = 100


@dataclass(frozen=True)
class MessageCursor:
    conversation_id: UUID
    sequence: int
    message_id: UUID


@dataclass(frozen=True)
class MessagePageItem:
    message: MessageView
    cursor: str


@dataclass(frozen=True)
class MessagePage:
    results: tuple[MessagePageItem, ...]
    next_cursor: str | None
    has_more: bool


def _canonical_uuid(value, *, field_name: str) -> UUID:
    if not isinstance(value, str):
        raise InvalidCursorError(
            f"{field_name} inválido."
        )

    try:
        parsed = UUID(value)
    except (TypeError, ValueError, AttributeError):
        raise InvalidCursorError(
            f"{field_name} inválido."
        ) from None

    if str(parsed) != value:
        raise InvalidCursorError(
            f"{field_name} inválido."
        )

    return parsed


def encode_message_cursor(
    *,
    conversation_id,
    sequence: int,
    message_id,
) -> str:
    try:
        normalized_conversation = UUID(
            str(conversation_id)
        )
        normalized_message = UUID(
            str(message_id)
        )
    except (TypeError, ValueError, AttributeError):
        raise InvalidCursorError(
            "No se pudo construir el cursor."
        ) from None

    if (
        not isinstance(sequence, int)
        or isinstance(sequence, bool)
        or sequence < 1
    ):
        raise InvalidCursorError(
            "No se pudo construir el cursor."
        )

    payload = {
        "v": MESSAGE_CURSOR_VERSION,
        "conversation_id": str(
            normalized_conversation
        ),
        "sequence": sequence,
        "message_id": str(
            normalized_message
        ),
    }

    return signing.dumps(
        payload,
        salt=MESSAGE_CURSOR_SALT,
        serializer=signing.JSONSerializer,
        compress=False,
    )


def decode_message_cursor(
    value,
    *,
    expected_conversation_id=None,
) -> MessageCursor:
    if not isinstance(value, str) or not value:
        raise InvalidCursorError(
            "Cursor inválido."
        )

    try:
        payload = signing.loads(
            value,
            salt=MESSAGE_CURSOR_SALT,
            serializer=signing.JSONSerializer,
        )
    except signing.BadSignature as exc:
        raise InvalidCursorError(
            "Cursor inválido."
        ) from exc

    if not isinstance(payload, dict):
        raise InvalidCursorError(
            "Cursor inválido."
        )

    expected_fields = {
        "v",
        "conversation_id",
        "sequence",
        "message_id",
    }

    if set(payload) != expected_fields:
        raise InvalidCursorError(
            "Cursor inválido."
        )

    version = payload["v"]

    if (
        not isinstance(version, int)
        or isinstance(version, bool)
        or version != MESSAGE_CURSOR_VERSION
    ):
        raise InvalidCursorError(
            "Versión de cursor no soportada."
        )

    sequence = payload["sequence"]

    if (
        not isinstance(sequence, int)
        or isinstance(sequence, bool)
        or sequence < 1
    ):
        raise InvalidCursorError(
            "Cursor inválido."
        )

    conversation_id = _canonical_uuid(
        payload["conversation_id"],
        field_name="conversation_id",
    )
    message_id = _canonical_uuid(
        payload["message_id"],
        field_name="message_id",
    )

    if expected_conversation_id is not None:
        try:
            expected = UUID(
                str(expected_conversation_id)
            )
        except (
            TypeError,
            ValueError,
            AttributeError,
        ):
            raise InvalidCursorError(
                "Cursor inválido."
            ) from None

        if conversation_id != expected:
            raise InvalidCursorError(
                "El cursor no pertenece "
                "a esta Conversation."
            )

    return MessageCursor(
        conversation_id=conversation_id,
        sequence=sequence,
        message_id=message_id,
    )


CONVERSATION_CURSOR_VERSION = 1
CONVERSATION_CURSOR_SALT = (
    "heykids.messaging.conversation-cursor.v1"
)
CONVERSATION_PAGE_SIZE = 50


@dataclass(frozen=True)
class ConversationCursor:
    has_messages: bool
    sort_at: object
    conversation_id: UUID


@dataclass(frozen=True)
class ConversationPage:
    results: tuple
    next_cursor: str | None
    has_more: bool


def encode_conversation_cursor(
    *,
    has_messages,
    sort_at,
    conversation_id,
) -> str:
    if not isinstance(has_messages, bool):
        raise InvalidCursorError(
            "No se pudo construir el cursor."
        )

    if sort_at is None:
        raise InvalidCursorError(
            "No se pudo construir el cursor."
        )

    try:
        normalized_conversation = UUID(
            str(conversation_id)
        )
        sort_at_value = sort_at.isoformat()
    except (
        TypeError,
        ValueError,
        AttributeError,
    ):
        raise InvalidCursorError(
            "No se pudo construir el cursor."
        ) from None

    payload = {
        "v": CONVERSATION_CURSOR_VERSION,
        "has_messages": has_messages,
        "sort_at": sort_at_value,
        "conversation_id": str(
            normalized_conversation
        ),
    }

    return signing.dumps(
        payload,
        salt=CONVERSATION_CURSOR_SALT,
        serializer=signing.JSONSerializer,
        compress=False,
    )


def decode_conversation_cursor(
    value,
) -> ConversationCursor:
    from django.utils import timezone
    from django.utils.dateparse import parse_datetime

    if not isinstance(value, str) or not value:
        raise InvalidCursorError(
            "Cursor inválido."
        )

    try:
        payload = signing.loads(
            value,
            salt=CONVERSATION_CURSOR_SALT,
            serializer=signing.JSONSerializer,
        )
    except signing.BadSignature as exc:
        raise InvalidCursorError(
            "Cursor inválido."
        ) from exc

    if not isinstance(payload, dict):
        raise InvalidCursorError(
            "Cursor inválido."
        )

    expected_fields = {
        "v",
        "has_messages",
        "sort_at",
        "conversation_id",
    }

    if set(payload) != expected_fields:
        raise InvalidCursorError(
            "Cursor inválido."
        )

    version = payload["v"]

    if (
        not isinstance(version, int)
        or isinstance(version, bool)
        or version != CONVERSATION_CURSOR_VERSION
    ):
        raise InvalidCursorError(
            "Versión de cursor no soportada."
        )

    has_messages = payload["has_messages"]

    if not isinstance(has_messages, bool):
        raise InvalidCursorError(
            "Cursor inválido."
        )

    if not isinstance(
        payload["sort_at"],
        str,
    ):
        raise InvalidCursorError(
            "Cursor inválido."
        )

    sort_at = parse_datetime(
        payload["sort_at"]
    )

    if (
        sort_at is None
        or timezone.is_naive(sort_at)
    ):
        raise InvalidCursorError(
            "Cursor inválido."
        )

    conversation_id = _canonical_uuid(
        payload["conversation_id"],
        field_name="conversation_id",
    )

    return ConversationCursor(
        has_messages=has_messages,
        sort_at=sort_at,
        conversation_id=conversation_id,
    )
