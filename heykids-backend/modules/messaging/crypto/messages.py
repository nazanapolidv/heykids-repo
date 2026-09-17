import json
import secrets
from dataclasses import dataclass
from uuid import UUID

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import (
    AESGCM,
)

from modules.messaging.crypto.exceptions import (
    CryptoIntegrityError,
    CryptoValidationError,
)
from modules.messaging.crypto.keys import (
    DEK_BYTES,
    GCM_NONCE_BYTES,
)


MESSAGE_AAD_DOMAIN = "heykids:messaging:message:v1"


@dataclass(frozen=True)
class EncryptedMessage:
    ciphertext: bytes
    nonce: bytes


def _canonical_uuid(value, *, field_name: str) -> str:
    try:
        return str(UUID(str(value)))
    except (TypeError, ValueError, AttributeError) as exc:
        raise CryptoValidationError(
            f"{field_name} debe ser un UUID válido."
        ) from exc


def _validate_dek(dek: bytes) -> None:
    if (
        not isinstance(dek, bytes)
        or len(dek) != DEK_BYTES
    ):
        raise CryptoValidationError(
            "dek debe contener exactamente 32 bytes."
        )


def build_message_aad(
    *,
    message_id,
    conversation_id,
    sender_id,
    authorization_relationship_id,
    client_message_id,
    conversation_key_id,
) -> bytes:
    """
    AAD v1 de Message.

    sequence se excluye deliberadamente del contrato
    criptográfico.
    """

    payload = {
        "authorization_relationship_id": _canonical_uuid(
            authorization_relationship_id,
            field_name="authorization_relationship_id",
        ),
        "client_message_id": _canonical_uuid(
            client_message_id,
            field_name="client_message_id",
        ),
        "conversation_id": _canonical_uuid(
            conversation_id,
            field_name="conversation_id",
        ),
        "conversation_key_id": _canonical_uuid(
            conversation_key_id,
            field_name="conversation_key_id",
        ),
        "domain": MESSAGE_AAD_DOMAIN,
        "message_id": _canonical_uuid(
            message_id,
            field_name="message_id",
        ),
        "sender_id": _canonical_uuid(
            sender_id,
            field_name="sender_id",
        ),
    }

    return json.dumps(
        payload,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=True,
    ).encode("ascii")


def encrypt_message(
    *,
    plaintext: str,
    dek: bytes,
    message_id,
    conversation_id,
    sender_id,
    authorization_relationship_id,
    client_message_id,
    conversation_key_id,
) -> EncryptedMessage:
    if not isinstance(plaintext, str):
        raise CryptoValidationError(
            "plaintext debe ser str."
        )

    _validate_dek(dek)

    aad = build_message_aad(
        message_id=message_id,
        conversation_id=conversation_id,
        sender_id=sender_id,
        authorization_relationship_id=(
            authorization_relationship_id
        ),
        client_message_id=client_message_id,
        conversation_key_id=conversation_key_id,
    )

    nonce = secrets.token_bytes(GCM_NONCE_BYTES)

    ciphertext = AESGCM(dek).encrypt(
        nonce,
        plaintext.encode("utf-8"),
        aad,
    )

    return EncryptedMessage(
        ciphertext=ciphertext,
        nonce=nonce,
    )


def decrypt_message(
    *,
    ciphertext: bytes,
    nonce: bytes,
    dek: bytes,
    message_id,
    conversation_id,
    sender_id,
    authorization_relationship_id,
    client_message_id,
    conversation_key_id,
) -> str:
    _validate_dek(dek)

    if (
        not isinstance(nonce, bytes)
        or len(nonce) != GCM_NONCE_BYTES
    ):
        raise CryptoIntegrityError(
            "El nonce del mensaje es inválido."
        )

    if (
        not isinstance(ciphertext, bytes)
        or len(ciphertext) < 16
    ):
        raise CryptoIntegrityError(
            "El ciphertext del mensaje es inválido."
        )

    aad = build_message_aad(
        message_id=message_id,
        conversation_id=conversation_id,
        sender_id=sender_id,
        authorization_relationship_id=(
            authorization_relationship_id
        ),
        client_message_id=client_message_id,
        conversation_key_id=conversation_key_id,
    )

    try:
        plaintext = AESGCM(dek).decrypt(
            nonce,
            ciphertext,
            aad,
        )
    except InvalidTag as exc:
        raise CryptoIntegrityError(
            "No fue posible autenticar el mensaje."
        ) from exc

    try:
        return plaintext.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise CryptoIntegrityError(
            "El plaintext autenticado no es UTF-8 válido."
        ) from exc
