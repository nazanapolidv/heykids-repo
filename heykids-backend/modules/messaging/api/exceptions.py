from rest_framework.exceptions import APIException

from modules.moderation.exceptions import (
    FingerprintKeyUnavailableError,
    ModerationConfigurationError,
    ModerationDomainError,
    ModerationIdempotencyConflictError,
    ModerationStateError,
    ModerationValidationError,
)

from modules.messaging.crypto import (
    CryptoConfigurationError,
    CryptoIntegrityError,
    CryptoValidationError,
    KeyUnavailableError,
)
from modules.messaging.exceptions import (
    CommunicationUnavailableError,
    ConversationScopeError,
    IdempotencyConflictError,
    MessageBlockedError,
    MessagingDomainError,
    MessagingInvalidRequestError,
    MessagingResourceNotFoundError,
    MessagingStateError,
)


class MessagingAPIException(APIException):
    messaging_code = "internal_error"


class MessagingInvalidRequestAPIError(
    MessagingAPIException
):
    status_code = 400
    default_detail = "La solicitud no es válida."
    default_code = "invalid_request"
    messaging_code = "invalid_request"


class MessagingRoleNotAllowedAPIError(
    MessagingAPIException
):
    status_code = 403
    default_detail = "La operación no está habilitada."
    default_code = "role_not_allowed"
    messaging_code = "role_not_allowed"


class MessagingFeatureDisabledAPIError(MessagingAPIException):
    """Feature de supervisión no disponible para adultos autenticados."""

    status_code = 403
    default_detail = (
        "La supervisión no está disponible actualmente."
    )
    default_code = "feature_disabled"
    messaging_code = "feature_disabled"


class MessagingNotFoundAPIError(
    MessagingAPIException
):
    status_code = 404
    default_detail = "Recurso no encontrado."
    default_code = "resource_not_found"
    messaging_code = "resource_not_found"


class MessagingCommunicationUnavailableAPIError(
    MessagingAPIException
):
    status_code = 409
    default_detail = (
        "La operación no está disponible actualmente."
    )
    default_code = "communication_unavailable"
    messaging_code = "communication_unavailable"


class MessagingIdempotencyConflictAPIError(
    MessagingAPIException
):
    status_code = 409
    default_detail = (
        "La solicitud reutiliza un identificador "
        "de forma incompatible."
    )
    default_code = "idempotency_conflict"
    messaging_code = "idempotency_conflict"


class MessagingMessageBlockedAPIError(
    MessagingAPIException
):
    status_code = 422
    default_detail = (
        "El mensaje no se envió por las reglas "
        "de seguridad del chat."
    )
    default_code = "message_blocked"
    messaging_code = "message_blocked"


class MessagingServiceUnavailableAPIError(
    MessagingAPIException
):
    status_code = 503
    default_detail = "No se pudo completar la operación."
    default_code = "service_unavailable"
    messaging_code = "service_unavailable"


class MessagingInternalAPIError(
    MessagingAPIException
):
    status_code = 500
    default_detail = "No se pudo completar la operación."
    default_code = "internal_error"
    messaging_code = "internal_error"


def translate_messaging_error(exc):
    """
    Traduce errores conocidos sin exponer estado interno,
    relaciones, claves ni detalles criptográficos.
    """

    if isinstance(
        exc,
        MessagingResourceNotFoundError,
    ):
        return MessagingNotFoundAPIError()

    if isinstance(
        exc,
        ConversationScopeError,
    ):
        return MessagingRoleNotAllowedAPIError()

    if isinstance(
        exc,
        CommunicationUnavailableError,
    ):
        return (
            MessagingCommunicationUnavailableAPIError()
        )

    if isinstance(
        exc,
        MessageBlockedError,
    ):
        return MessagingMessageBlockedAPIError()

    if isinstance(
        exc,
        (
            IdempotencyConflictError,
            ModerationIdempotencyConflictError,
        ),
    ):
        return MessagingIdempotencyConflictAPIError()

    if isinstance(
        exc,
        MessagingInvalidRequestError,
    ):
        return MessagingInvalidRequestAPIError()

    if isinstance(
        exc,
        (
            CryptoConfigurationError,
            KeyUnavailableError,
            ModerationConfigurationError,
            FingerprintKeyUnavailableError,
        ),
    ):
        return MessagingServiceUnavailableAPIError()

    if isinstance(
        exc,
        (
            CryptoIntegrityError,
            CryptoValidationError,
            MessagingStateError,
            ModerationValidationError,
            ModerationStateError,
        ),
    ):
        return MessagingInternalAPIError()

    if isinstance(
        exc,
        (
            MessagingDomainError,
            ModerationDomainError,
        ),
    ):
        return MessagingInternalAPIError()

    raise TypeError(
        "Se esperaba un error conocido de Messaging."
    )
