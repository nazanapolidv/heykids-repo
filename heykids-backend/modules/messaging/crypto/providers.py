import base64
import binascii
from typing import Protocol

from django.conf import settings

from modules.messaging.crypto.exceptions import (
    CryptoConfigurationError,
    KeyUnavailableError,
)


KEK_BYTES = 32


class KeyProvider(Protocol):
    """
    Abstracción para obtener KEKs por versión.

    La implementación MVP usa variables de entorno. El contrato
    permite sustituirla posteriormente por KMS/HSM sin modificar
    los consumidores criptográficos.
    """

    @property
    def current_version(self) -> str:
        ...

    def get_kek(self, version: str) -> bytes:
        ...


class EnvKeyProvider:
    """
    KeyProvider MVP respaldado por variables de entorno.

    Mantiene una única KEK actual. La clave nunca se persiste
    en PostgreSQL ni se deriva de Django SECRET_KEY.
    """

    def __init__(self):
        version = getattr(
            settings,
            "MESSAGING_KEK_VERSION",
            "",
        )
        encoded_key = getattr(
            settings,
            "MESSAGING_KEK_B64",
            "",
        )

        if not isinstance(version, str) or not version.strip():
            raise CryptoConfigurationError(
                "MESSAGING_KEK_VERSION no está configurada."
            )

        if (
            not isinstance(encoded_key, str)
            or not encoded_key.strip()
        ):
            raise CryptoConfigurationError(
                "MESSAGING_KEK_B64 no está configurada."
            )

        version = version.strip()
        encoded_key = encoded_key.strip()

        try:
            key = base64.b64decode(
                encoded_key,
                validate=True,
            )
        except (binascii.Error, ValueError) as exc:
            raise CryptoConfigurationError(
                "MESSAGING_KEK_B64 no contiene Base64 válido."
            ) from exc

        if len(key) != KEK_BYTES:
            raise CryptoConfigurationError(
                "La KEK de Messaging debe tener "
                "exactamente 32 bytes."
            )

        django_secret = str(settings.SECRET_KEY)

        if encoded_key == django_secret:
            raise CryptoConfigurationError(
                "La KEK de Messaging no puede reutilizar "
                "DJANGO_SECRET_KEY."
            )

        try:
            django_secret_bytes = django_secret.encode(
                "utf-8"
            )
        except UnicodeEncodeError as exc:
            raise CryptoConfigurationError(
                "DJANGO_SECRET_KEY no posee una "
                "representación UTF-8 válida."
            ) from exc

        if key == django_secret_bytes:
            raise CryptoConfigurationError(
                "La KEK de Messaging no puede reutilizar "
                "DJANGO_SECRET_KEY."
            )

        self._current_version = version
        self._key = key

    @property
    def current_version(self) -> str:
        return self._current_version

    def get_kek(self, version: str) -> bytes:
        if version != self._current_version:
            raise KeyUnavailableError(
                "La versión de KEK solicitada "
                "no está disponible."
            )

        return self._key
