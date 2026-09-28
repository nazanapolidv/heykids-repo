class RiskDomainError(Exception):
    """Error base del dominio Risk."""


class RiskValidationError(RiskDomainError):
    """Entrada o contrato interno inválido para Risk."""


class RiskConfigurationError(RiskDomainError):
    """Configuración funcional inválida de Risk."""


class RiskPolicyCompatibilityError(RiskConfigurationError):
    """La evidencia M5 no es compatible con el contrato Risk activo."""


class RiskStateError(RiskDomainError):
    """Estado persistente o resultado interno inconsistente."""


class RiskIdempotencyConflictError(RiskDomainError):
    """La persistencia existente contradice el resultado determinístico."""
