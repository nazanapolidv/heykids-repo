from rest_framework.exceptions import (
    APIException,
    NotFound,
    PermissionDenied,
    ValidationError,
)

from modules.contacts.exceptions import (
    ContactDomainError,
    ContactPairEligibilityError,
    ContactRequestConflictError,
    ContactRequestEligibilityError,
    DiscoveryTokenEligibilityError,
    DiscoveryTokenGenerationError,
    DiscoveryTokenInvalidError,
    ContactApprovalNotFoundError,
    ContactDecisionConflictError,
    ContactDecisionEligibilityError,
    ContactDecisionInvalidError,
    ContactCancellationConflictError,
    ContactCancellationEligibilityError,
    ContactRequestNotFoundError,
    ContactRelationshipNotFoundError,
    ContactRevocationEligibilityError,
    ContactRevocationConflictError,
    ContactBlockConflictError,
    ContactBlockEligibilityError,
    ContactBlockNotFoundError,
    ContactBlockReasonInvalidError,
    ContactBlockResolutionNotFoundError,
    ContactBlockResolutionEligibilityError,
    ContactBlockResolutionConflictError,
    ContactDiscoveryNotFoundError
)


class ConflictError(APIException):
    status_code = 409
    default_detail = "La operación no es compatible con el estado actual."
    default_code = "contact_conflict"


class DiscoveryUnavailableError(APIException):
    status_code = 503
    default_detail = "No se pudo completar la operación."
    default_code = "discovery_unavailable"


_NOT_FOUND_ERRORS = (
    ContactDiscoveryNotFoundError,
    ContactApprovalNotFoundError,
    ContactRequestNotFoundError,
    ContactRelationshipNotFoundError,
    ContactBlockNotFoundError,
    ContactBlockResolutionNotFoundError,
)

_ELIGIBILITY_ERRORS = (
    ContactPairEligibilityError,
    ContactRequestEligibilityError,
    DiscoveryTokenEligibilityError,
    ContactDecisionEligibilityError,
    ContactCancellationEligibilityError,
    ContactRevocationEligibilityError,
    ContactBlockEligibilityError,
    ContactBlockResolutionEligibilityError,
)

_INVALID_ERRORS = (
    DiscoveryTokenInvalidError,
    ContactDecisionInvalidError,
    ContactBlockReasonInvalidError,
)

_CONFLICT_ERRORS = (
    ContactRequestConflictError,
    ContactDecisionConflictError,
    ContactCancellationConflictError,
    ContactRevocationConflictError,
    ContactBlockConflictError,
    ContactBlockResolutionConflictError,
)


def translate_contact_error(exc: ContactDomainError) -> APIException:
    """
    Traduce errores de dominio a respuestas HTTP sin exponer
    identificadores, estados internos ni información de terceros.

    Los errores desconocidos de dominio no se convierten
    automáticamente en conflictos: fallan con una respuesta 500.
    """

    if not isinstance(exc, ContactDomainError):
        raise TypeError("Se esperaba un error de dominio de Contacts.")

    if isinstance(exc, _NOT_FOUND_ERRORS):
        return NotFound("Recurso no encontrado.")

    if isinstance(exc, _ELIGIBILITY_ERRORS):
        return PermissionDenied(
            "La operación no está habilitada."
        )

    if isinstance(exc, _INVALID_ERRORS):
        return ValidationError(
            {"detail": ["Datos inválidos o no disponibles."]}
        )

    if isinstance(exc, _CONFLICT_ERRORS):
        return ConflictError()

    if isinstance(exc, DiscoveryTokenGenerationError):
        return DiscoveryUnavailableError()

    return APIException("No se pudo completar la operación.")
