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
from modules.messaging.crypto.providers import KeyProvider


DEK_BYTES = 32
GCM_NONCE_BYTES = 12
WRAPPED_DEK_BYTES = DEK_BYTES + 16

KEY_WRAP_DOMAIN = (
    "heykids:messaging:conversation-key-wrap:v1"
)


@dataclass(frozen=True)
class WrappedDEK:
    wrapped_dek: bytes
    nonce: bytes
    kek_version: str


def _canonical_uuid(value, *, field_name: str) -> str:
    try:
        return str(UUID(str(value)))
    except (TypeError, ValueError, AttributeError) as exc:
        raise CryptoValidationError(
            f"{field_name} debe ser un UUID válido."
        ) from exc


def _validate_256_bit_key(
    value: bytes,
    *,
    field_name: str,
) -> None:
    if (
        not isinstance(value, bytes)
        or len(value) != DEK_BYTES
    ):
        raise CryptoValidationError(
            f"{field_name} debe contener exactamente "
            "32 bytes."
        )


def build_key_wrap_aad(
    *,
    conversation_key_id,
    conversation_id,
    key_version: int,
    kek_version: str,
) -> bytes:
    if (
        not isinstance(key_version, int)
        or isinstance(key_version, bool)
        or key_version < 1
    ):
        raise CryptoValidationError(
            "key_version debe ser un entero positivo."
        )

    if (
        not isinstance(kek_version, str)
        or not kek_version.strip()
    ):
        raise CryptoValidationError(
            "kek_version no puede estar vacío."
        )

    payload = {
        "conversation_id": _canonical_uuid(
            conversation_id,
            field_name="conversation_id",
        ),
        "conversation_key_id": _canonical_uuid(
            conversation_key_id,
            field_name="conversation_key_id",
        ),
        "domain": KEY_WRAP_DOMAIN,
        "kek_version": kek_version.strip(),
        "key_version": key_version,
    }

    return json.dumps(
        payload,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=True,
    ).encode("ascii")


def generate_dek() -> bytes:
    return secrets.token_bytes(DEK_BYTES)


def wrap_dek(
    *,
    dek: bytes,
    conversation_key_id,
    conversation_id,
    key_version: int,
    key_provider: KeyProvider,
) -> WrappedDEK:
    _validate_256_bit_key(
        dek,
        field_name="dek",
    )

    kek_version = key_provider.current_version
    kek = key_provider.get_kek(kek_version)

    _validate_256_bit_key(
        kek,
        field_name="kek",
    )

    aad = build_key_wrap_aad(
        conversation_key_id=conversation_key_id,
        conversation_id=conversation_id,
        key_version=key_version,
        kek_version=kek_version,
    )

    nonce = secrets.token_bytes(GCM_NONCE_BYTES)

    wrapped_dek = AESGCM(kek).encrypt(
        nonce,
        dek,
        aad,
    )

    return WrappedDEK(
        wrapped_dek=wrapped_dek,
        nonce=nonce,
        kek_version=kek_version,
    )


def unwrap_dek(
    *,
    wrapped_dek: bytes,
    nonce: bytes,
    conversation_key_id,
    conversation_id,
    key_version: int,
    kek_version: str,
    key_provider: KeyProvider,
) -> bytes:
    if (
        not isinstance(nonce, bytes)
        or len(nonce) != GCM_NONCE_BYTES
    ):
        raise CryptoIntegrityError(
            "El nonce de wrapping es inválido."
        )

    if (
        not isinstance(wrapped_dek, bytes)
        or len(wrapped_dek) != WRAPPED_DEK_BYTES
    ):
        raise CryptoIntegrityError(
            "El wrapped DEK es inválido."
        )

    kek = key_provider.get_kek(kek_version)

    _validate_256_bit_key(
        kek,
        field_name="kek",
    )

    aad = build_key_wrap_aad(
        conversation_key_id=conversation_key_id,
        conversation_id=conversation_id,
        key_version=key_version,
        kek_version=kek_version,
    )

    try:
        dek = AESGCM(kek).decrypt(
            nonce,
            wrapped_dek,
            aad,
        )
    except InvalidTag as exc:
        raise CryptoIntegrityError(
            "No fue posible autenticar el DEK."
        ) from exc

    _validate_256_bit_key(
        dek,
        field_name="dek",
    )

    return dek


def rewrap_dek(
    *,
    wrapped_dek: bytes,
    nonce: bytes,
    conversation_key_id,
    conversation_id,
    key_version: int,
    kek_version: str,
    old_key_provider: KeyProvider,
    new_key_provider: KeyProvider,
) -> WrappedDEK:
    """
    Reprotege una DEK sin recifrar mensajes históricos.
    """

    dek = unwrap_dek(
        wrapped_dek=wrapped_dek,
        nonce=nonce,
        conversation_key_id=conversation_key_id,
        conversation_id=conversation_id,
        key_version=key_version,
        kek_version=kek_version,
        key_provider=old_key_provider,
    )

    return wrap_dek(
        dek=dek,
        conversation_key_id=conversation_key_id,
        conversation_id=conversation_id,
        key_version=key_version,
        key_provider=new_key_provider,
    )
