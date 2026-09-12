class MessagingDomainError(Exception):
    """Error base del dominio Messaging."""


class ConversationNotFoundError(MessagingDomainError):
    """La Conversation no existe o no puede resolverse."""


class ConversationScopeError(MessagingDomainError):
    """El actor no pertenece al scope de la Conversation."""


class CommunicationUnavailableError(MessagingDomainError):
    """La comunicación actual entre los menores no está permitida."""


class IdempotencyConflictError(MessagingDomainError):
    """
    El client_message_id ya fue utilizado para otro contenido
    o target.
    """


class MessagingStateError(MessagingDomainError):
    """El estado persistente de Messaging no es consistente."""
