class ModerationDomainError(Exception):
    """Error base del dominio Moderation."""


class ModerationValidationError(ModerationDomainError):
    """Entrada o contrato interno inválido para Moderation."""


class ModerationConfigurationError(ModerationDomainError):
    """Configuración criptográfica o funcional inválida."""


class FingerprintKeyUnavailableError(ModerationDomainError):
    """La versión solicitada de la clave HMAC no está disponible."""


class ModerationStateError(ModerationDomainError):
    """Estado persistente o resultado interno inconsistente."""


class ModerationIdempotencyConflictError(
    ModerationDomainError
):
    """
    client_message_id ya fue utilizado para una operación
    de Moderation con otro target o contenido.
    """
