class MessagingCryptoError(Exception):
    """Error base de la infraestructura criptográfica de Messaging."""


class CryptoConfigurationError(MessagingCryptoError):
    """La configuración criptográfica no es válida."""


class KeyUnavailableError(MessagingCryptoError):
    """La versión de KEK solicitada no está disponible."""


class CryptoIntegrityError(MessagingCryptoError):
    """
    El material cifrado no pudo autenticarse o está corrupto.
    """


class CryptoValidationError(MessagingCryptoError):
    """Los parámetros criptográficos recibidos no son válidos."""
