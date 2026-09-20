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
MESSAGE_AAD_DOMAIN_V2 = "heykids:messaging:message:v2"
MESSAGE_AAD_DOMAIN_V3 = "heykids:messaging:message:v3"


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



def _build_adult_message_aad(
    *,
    domain: str,
    conversation_type: str,
    authorization_type: str,
    relationship_field: str,
    relationship_id,
    message_id,
    conversation_id,
    sender_id,
    client_message_id,
    conversation_key_id,
) -> bytes:
    payload = {
        "authorization_type": authorization_type,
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
        "conversation_type": conversation_type,
        "domain": domain,
        "message_id": _canonical_uuid(
            message_id,
            field_name="message_id",
        ),
        relationship_field: _canonical_uuid(
            relationship_id,
            field_name=relationship_field,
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


def build_message_aad_v2(
    *,
    message_id,
    conversation_id,
    sender_id,
    guardian_relationship_id,
    client_message_id,
    conversation_key_id,
) -> bytes:
    """AAD v2 para mensajes CHILD_GUARDIAN."""
    return _build_adult_message_aad(
        domain=MESSAGE_AAD_DOMAIN_V2,
        conversation_type="CHILD_GUARDIAN",
        authorization_type="GUARDIAN_RELATIONSHIP",
        relationship_field="guardian_relationship_id",
        relationship_id=guardian_relationship_id,
        message_id=message_id,
        conversation_id=conversation_id,
        sender_id=sender_id,
        client_message_id=client_message_id,
        conversation_key_id=conversation_key_id,
    )


def build_message_aad_v3(
    *,
    message_id,
    conversation_id,
    sender_id,
    adult_contact_relationship_id,
    client_message_id,
    conversation_key_id,
) -> bytes:
    """AAD v3 para mensajes CHILD_AUTHORIZED_ADULT."""
    return _build_adult_message_aad(
        domain=MESSAGE_AAD_DOMAIN_V3,
        conversation_type="CHILD_AUTHORIZED_ADULT",
        authorization_type="ADULT_CONTACT_RELATIONSHIP",
        relationship_field="adult_contact_relationship_id",
        relationship_id=adult_contact_relationship_id,
        message_id=message_id,
        conversation_id=conversation_id,
        sender_id=sender_id,
        client_message_id=client_message_id,
        conversation_key_id=conversation_key_id,
    )


def _encrypt_with_aad(*, plaintext: str, dek: bytes, aad: bytes) -> EncryptedMessage:
    if not isinstance(plaintext, str):
        raise CryptoValidationError("plaintext debe ser str.")
    _validate_dek(dek)
    nonce = secrets.token_bytes(GCM_NONCE_BYTES)
    ciphertext = AESGCM(dek).encrypt(nonce, plaintext.encode("utf-8"), aad)
    return EncryptedMessage(ciphertext=ciphertext, nonce=nonce)


def _decrypt_with_aad(*, ciphertext: bytes, nonce: bytes, dek: bytes, aad: bytes) -> str:
    _validate_dek(dek)
    if not isinstance(nonce, bytes) or len(nonce) != GCM_NONCE_BYTES:
        raise CryptoIntegrityError("El nonce del mensaje es inválido.")
    if not isinstance(ciphertext, bytes) or len(ciphertext) < 16:
        raise CryptoIntegrityError("El ciphertext del mensaje es inválido.")
    try:
        plaintext = AESGCM(dek).decrypt(nonce, ciphertext, aad)
    except InvalidTag as exc:
        raise CryptoIntegrityError("No fue posible autenticar el mensaje.") from exc
    try:
        return plaintext.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise CryptoIntegrityError("El plaintext autenticado no es UTF-8 válido.") from exc


def encrypt_message_for_authorization(
    *, plaintext: str, dek: bytes, aad_version: int,
    message_id, conversation_id, sender_id, client_message_id,
    conversation_key_id, authorization_relationship_id=None,
    guardian_relationship_id=None, adult_contact_relationship_id=None,
) -> EncryptedMessage:
    if aad_version == 1:
        return encrypt_message(
            plaintext=plaintext, dek=dek, message_id=message_id,
            conversation_id=conversation_id, sender_id=sender_id,
            authorization_relationship_id=authorization_relationship_id,
            client_message_id=client_message_id,
            conversation_key_id=conversation_key_id,
        )
    if aad_version == 2:
        aad = build_message_aad_v2(
            message_id=message_id, conversation_id=conversation_id,
            sender_id=sender_id, guardian_relationship_id=guardian_relationship_id,
            client_message_id=client_message_id, conversation_key_id=conversation_key_id,
        )
        return _encrypt_with_aad(plaintext=plaintext, dek=dek, aad=aad)
    if aad_version == 3:
        aad = build_message_aad_v3(
            message_id=message_id, conversation_id=conversation_id,
            sender_id=sender_id,
            adult_contact_relationship_id=adult_contact_relationship_id,
            client_message_id=client_message_id, conversation_key_id=conversation_key_id,
        )
        return _encrypt_with_aad(plaintext=plaintext, dek=dek, aad=aad)
    raise CryptoValidationError("aad_version no soportada.")


def decrypt_message_for_authorization(
    *, ciphertext: bytes, nonce: bytes, dek: bytes, aad_version: int,
    message_id, conversation_id, sender_id, client_message_id,
    conversation_key_id, authorization_relationship_id=None,
    guardian_relationship_id=None, adult_contact_relationship_id=None,
) -> str:
    if aad_version == 1:
        return decrypt_message(
            ciphertext=ciphertext, nonce=nonce, dek=dek, message_id=message_id,
            conversation_id=conversation_id, sender_id=sender_id,
            authorization_relationship_id=authorization_relationship_id,
            client_message_id=client_message_id,
            conversation_key_id=conversation_key_id,
        )
    if aad_version == 2:
        aad = build_message_aad_v2(
            message_id=message_id, conversation_id=conversation_id,
            sender_id=sender_id, guardian_relationship_id=guardian_relationship_id,
            client_message_id=client_message_id, conversation_key_id=conversation_key_id,
        )
        return _decrypt_with_aad(ciphertext=ciphertext, nonce=nonce, dek=dek, aad=aad)
    if aad_version == 3:
        aad = build_message_aad_v3(
            message_id=message_id, conversation_id=conversation_id,
            sender_id=sender_id, adult_contact_relationship_id=adult_contact_relationship_id,
            client_message_id=client_message_id, conversation_key_id=conversation_key_id,
        )
        return _decrypt_with_aad(ciphertext=ciphertext, nonce=nonce, dek=dek, aad=aad)
    raise CryptoValidationError("aad_version no soportada.")
