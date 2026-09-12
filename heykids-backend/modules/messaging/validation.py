import unicodedata
import uuid


MAX_MESSAGE_CHARACTERS = 2000
MAX_MESSAGE_UTF8_BYTES = 8192


class MessageInputValidationError(ValueError):
    """Input de Messaging inválido."""


def normalize_message_body(body: str) -> str:
    """
    Normalización canónica M4.

    - CRLF / CR -> LF
    - Unicode NFC
    - preserva espacios, mayúsculas, acentos y emoji
    - rechaza contenido vacío o compuesto sólo por whitespace
    - máximo 2000 caracteres Unicode
    - máximo 8192 bytes UTF-8
    """

    if not isinstance(body, str):
        raise MessageInputValidationError(
            "body debe ser str."
        )

    normalized = body.replace(
        "\r\n",
        "\n",
    ).replace(
        "\r",
        "\n",
    )

    normalized = unicodedata.normalize(
        "NFC",
        normalized,
    )

    if not normalized or not normalized.strip():
        raise MessageInputValidationError(
            "body no puede estar vacío."
        )

    if len(normalized) > MAX_MESSAGE_CHARACTERS:
        raise MessageInputValidationError(
            "body excede 2000 caracteres."
        )

    if (
        len(normalized.encode("utf-8"))
        > MAX_MESSAGE_UTF8_BYTES
    ):
        raise MessageInputValidationError(
            "body excede 8192 bytes UTF-8."
        )

    return normalized


def normalize_client_message_id(value) -> uuid.UUID:
    try:
        return uuid.UUID(str(value))
    except (TypeError, ValueError, AttributeError) as exc:
        raise MessageInputValidationError(
            "client_message_id debe ser un UUID válido."
        ) from exc
