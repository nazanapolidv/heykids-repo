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

class ContactApprovalNotFoundError(ContactDomainError):
    """
    La aprobación solicitada no existe dentro del alcance esperado.
    """


class ContactDecisionInvalidError(ContactDomainError):
    """
    La decisión solicitada no es APPROVED ni REJECTED.
    """


class ContactDecisionEligibilityError(ContactDomainError):
    """
    El actor o la estructura actual no permiten decidir la aprobación.
    """


class ContactDecisionConflictError(ContactDomainError):
    """
    La aprobación o la solicitud ya se encuentra en un estado terminal
    incompatible con una nueva decisión.
    """

class ContactRequestNotFoundError(ContactDomainError):
    """
    La solicitud no existe o no pertenece al actor que intenta acceder.
    """


class ContactCancellationEligibilityError(ContactDomainError):
    """
    El actor no es un CHILD activo habilitado para cancelar.
    """


class ContactCancellationConflictError(ContactDomainError):
    """
    La solicitud ya no está PENDING y no puede cancelarse.
    """

class ContactRelationshipNotFoundError(ContactDomainError):
    """
    La relación no existe o está fuera del alcance del actor.
    """


class ContactRevocationEligibilityError(ContactDomainError):
    """
    El actor no es una cuenta adulta activa habilitada para revocar.
    """


class ContactRevocationConflictError(ContactDomainError):
    """
    La relación ya no está ACTIVE y no puede volver a revocarse.
    """

class ContactBlockNotFoundError(ContactDomainError):
    """
    La relación no existe o no pertenece al CHILD que intenta bloquear.
    """


class ContactBlockEligibilityError(ContactDomainError):
    """
    El actor no es un CHILD activo habilitado para bloquear.
    """


class ContactBlockReasonInvalidError(ContactDomainError):
    """
    El motivo de bloqueo no pertenece al catálogo permitido.
    """


class ContactBlockConflictError(ContactDomainError):
    """
    La relación no está ACTIVE o ya existe un bloqueo activo
    en la misma dirección.
    """

class ContactBlockResolutionNotFoundError(ContactDomainError):
    """
    El bloqueo no existe o está fuera del alcance del actor.
    """


class ContactBlockResolutionEligibilityError(ContactDomainError):
    """
    El actor no está habilitado para resolver el bloqueo.
    """


class ContactBlockResolutionConflictError(ContactDomainError):
    """
    El bloqueo ya no está ACTIVE y no puede volver a resolverse.
    """

class ContactDiscoveryNotFoundError(ContactDomainError):
    """
    El CHILD no está disponible para discovery dentro del
    alcance autorizado del solicitante.
    """