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
