class MessagingDomainError(Exception):
    """Error base del dominio Messaging."""


class MessagingResourceNotFoundError(MessagingDomainError):
    """
    Recurso inexistente o fuera del scope del actor.

    La API no distingue externamente ambos casos.
    """


class ConversationNotFoundError(
    MessagingResourceNotFoundError
):
    """La Conversation no existe o está fuera de scope."""


class RelationshipNotFoundError(
    MessagingResourceNotFoundError
):
    """
    La ContactRelationship no existe o no pertenece
    al CHILD solicitante.
    """


class ConversationScopeError(MessagingDomainError):
    """El actor no posee acceso válido a Messaging."""


class CommunicationUnavailableError(MessagingDomainError):
    """La comunicación actual entre los menores no está permitida."""


class IdempotencyConflictError(MessagingDomainError):
    """
    El client_message_id ya fue utilizado para otro contenido
    o target.
    """


class MessagingStateError(MessagingDomainError):
    """El estado persistente de Messaging no es consistente."""


class MessagingInvalidRequestError(MessagingDomainError):
    """La solicitud de Messaging contiene parámetros inválidos."""


class InvalidCursorError(MessagingInvalidRequestError):
    """El cursor de Messaging no es válido para esta operación."""


class MessagingInvalidRequestError(MessagingDomainError):
    """La solicitud de Messaging contiene parámetros inválidos."""


class InvalidCursorError(MessagingInvalidRequestError):
    """El cursor de Messaging no es válido para esta operación."""
