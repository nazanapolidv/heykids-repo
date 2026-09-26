import base64
import binascii
import hashlib
import hmac
import json
from typing import Protocol
from uuid import UUID

from django.conf import settings

from modules.moderation.dto import BodyFingerprint
from modules.moderation.exceptions import (
    FingerprintKeyUnavailableError,
    ModerationConfigurationError,
    ModerationValidationError,
)


FINGERPRINT_KEY_BYTES = 32
FINGERPRINT_DOMAIN = "heykids:moderation:body-fingerprint:v1"


class FingerprintKeyProvider(Protocol):
    """
    Abstracción para obtener claves HMAC de Moderation por versión.
    """

    @property
    def current_version(self) -> str:
        ...

    def get_key(self, version: str) -> bytes:
        ...


class EnvFingerprintKeyProvider:
    """
    Provider MVP respaldado por configuración externa.

    La clave:
    - no se persiste en PostgreSQL;
    - no deriva de DJANGO_SECRET_KEY;
    - no debe reutilizar MESSAGING_KEK_B64;
    - debe contener exactamente 32 bytes.
    """

    def __init__(self):
        version = getattr(
            settings,
            "MODERATION_FINGERPRINT_KEY_VERSION",
            "",
        )
        encoded_key = getattr(
            settings,
            "MODERATION_FINGERPRINT_KEY_B64",
            "",
        )

        if not isinstance(version, str) or not version.strip():
            raise ModerationConfigurationError(
                "MODERATION_FINGERPRINT_KEY_VERSION "
                "no está configurada."
            )

        if (
            not isinstance(encoded_key, str)
            or not encoded_key.strip()
        ):
            raise ModerationConfigurationError(
                "MODERATION_FINGERPRINT_KEY_B64 "
                "no está configurada."
            )

        version = version.strip()
        encoded_key = encoded_key.strip()

        try:
            key = base64.b64decode(
                encoded_key,
                validate=True,
            )
        except (binascii.Error, ValueError) as exc:
            raise ModerationConfigurationError(
                "MODERATION_FINGERPRINT_KEY_B64 "
                "no contiene Base64 válido."
            ) from exc

        if len(key) != FINGERPRINT_KEY_BYTES:
            raise ModerationConfigurationError(
                "La clave HMAC de Moderation debe tener "
                "exactamente 32 bytes."
            )

        django_secret = str(settings.SECRET_KEY)

        if encoded_key == django_secret:
            raise ModerationConfigurationError(
                "La clave HMAC de Moderation no puede reutilizar "
                "DJANGO_SECRET_KEY."
            )

        try:
            django_secret_bytes = django_secret.encode("utf-8")
        except UnicodeEncodeError as exc:
            raise ModerationConfigurationError(
                "DJANGO_SECRET_KEY no posee una representación "
                "UTF-8 válida."
            ) from exc

        if key == django_secret_bytes:
            raise ModerationConfigurationError(
                "La clave HMAC de Moderation no puede reutilizar "
                "DJANGO_SECRET_KEY."
            )

        messaging_kek_b64 = getattr(
            settings,
            "MESSAGING_KEK_B64",
            "",
        )

        if (
            isinstance(messaging_kek_b64, str)
            and messaging_kek_b64.strip()
        ):
            try:
                messaging_kek = base64.b64decode(
                    messaging_kek_b64.strip(),
                    validate=True,
                )
            except (binascii.Error, ValueError):
                messaging_kek = None

            if messaging_kek == key:
                raise ModerationConfigurationError(
                    "La clave HMAC de Moderation no puede reutilizar "
                    "MESSAGING_KEK_B64."
                )

        self._current_version = version
        self._key = key

    @property
    def current_version(self) -> str:
        return self._current_version

    def get_key(self, version: str) -> bytes:
        if version != self._current_version:
            raise FingerprintKeyUnavailableError(
                "La versión de clave HMAC solicitada "
                "no está disponible."
            )

        return self._key


def _canonical_uuid(value, *, field_name: str) -> str:
    try:
        return str(UUID(str(value)))
    except (TypeError, ValueError, AttributeError) as exc:
        raise ModerationValidationError(
            f"{field_name} debe ser un UUID válido."
        ) from exc


def build_fingerprint_payload(
    *,
    sender_id,
    conversation_id,
    client_message_id,
    normalized_body: str,
) -> bytes:
    """
    Serialización canónica autenticada por HMAC.

    `normalized_body` debe ser exactamente el body devuelto por
    Messaging.normalize_message_body(). Moderation no vuelve a
    normalizarlo ni modifica el contenido destinado a cifrado.
    """

    if not isinstance(normalized_body, str):
        raise ModerationValidationError(
            "normalized_body debe ser str."
        )

    payload = {
        "body": normalized_body,
        "client_message_id": _canonical_uuid(
            client_message_id,
            field_name="client_message_id",
        ),
        "conversation_id": _canonical_uuid(
            conversation_id,
            field_name="conversation_id",
        ),
        "domain": FINGERPRINT_DOMAIN,
        "sender_id": _canonical_uuid(
            sender_id,
            field_name="sender_id",
        ),
    }

    return json.dumps(
        payload,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    ).encode("utf-8")


def build_body_fingerprint(
    *,
    sender_id,
    conversation_id,
    client_message_id,
    normalized_body: str,
    key_provider: FingerprintKeyProvider | None = None,
    key_version: str | None = None,
) -> BodyFingerprint:
    provider = (
        key_provider
        if key_provider is not None
        else EnvFingerprintKeyProvider()
    )

    resolved_version = (
        provider.current_version
        if key_version is None
        else key_version
    )

    if (
        not isinstance(resolved_version, str)
        or not resolved_version.strip()
    ):
        raise ModerationConfigurationError(
            "La versión de clave HMAC de Moderation "
            "no es válida."
        )

    resolved_version = resolved_version.strip()
    key = provider.get_key(resolved_version)

    if (
        not isinstance(key, bytes)
        or len(key) != FINGERPRINT_KEY_BYTES
    ):
        raise ModerationConfigurationError(
            "La clave HMAC de Moderation debe contener "
            "exactamente 32 bytes."
        )

    payload = build_fingerprint_payload(
        sender_id=sender_id,
        conversation_id=conversation_id,
        client_message_id=client_message_id,
        normalized_body=normalized_body,
    )

    digest = hmac.new(
        key,
        payload,
        hashlib.sha256,
    ).digest()

    return BodyFingerprint(
        digest=digest,
        key_version=resolved_version,
    )
