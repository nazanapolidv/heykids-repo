class ContactDomainError(Exception):
    """
    Excepción base para errores de dominio del módulo Contacts.
    """


class ContactPairEligibilityError(ContactDomainError):
    """
    Los usuarios no pueden formar un ContactPair válido.
    """


class DiscoveryTokenEligibilityError(ContactDomainError):
    """
    El usuario no puede generar un token de discovery.
    """


class DiscoveryTokenGenerationError(ContactDomainError):
    """
    No fue posible generar de forma segura un token de discovery.
    """


class DiscoveryTokenInvalidError(ContactDomainError):
    """
    El token de discovery no existe, expiró, fue usado, fue revocado
    o ya no referencia un CHILD elegible.
    """


class ContactRequestEligibilityError(ContactDomainError):
    """
    Los participantes no cumplen las condiciones para iniciar
    actualmente una solicitud de contacto.
    """


class ContactRequestConflictError(ContactDomainError):
    """
    El par ya posee un estado incompatible con una nueva solicitud.
    """
