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
