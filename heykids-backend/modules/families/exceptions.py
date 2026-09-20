class FamilyDomainError(Exception):
    """
    Error base para reglas de dominio del módulo families.
    """

class InvalidFamilyNameError(FamilyDomainError):
    """
    El nombre proporcionado para la Family no es válido.
    """

    def __init__(self):
        super().__init__(
            "El nombre de la familia debe contener entre 1 y 100 caracteres."
        )

class FamilyCreatorNotEligibleError(FamilyDomainError):
    """
    El usuario no puede crear una Family.
    """

    def __init__(self):
        super().__init__(
            "Solo una cuenta adulta activa puede crear una familia."
        )

class FamilyAccessDeniedError(FamilyDomainError):
    """
    El usuario no posee autoridad suficiente sobre la Family.
    """

    def __init__(self):
        super().__init__(
            "El usuario no tiene permisos para realizar esta operación."
        )

class FamilyNotActiveError(FamilyDomainError):
    """
    La operación requiere una Family activa.
    """

    def __init__(self):
        super().__init__(
            "La familia no se encuentra activa."
        )

class FamilyHasActiveChildrenError(FamilyDomainError):
    """
    La Family no puede archivarse mientras posea menores activos.
    """

    def __init__(self):
        super().__init__(
            "La familia no puede archivarse mientras tenga menores activos."
        )

class FamilyHasPendingInvitationsError(FamilyDomainError):
    """
    La Family no puede archivarse mientras existan invitaciones pendientes.
    """

    def __init__(self):
        super().__init__(
            "La familia no puede archivarse mientras tenga invitaciones pendientes."
        )

class PrimaryGuardianCannotLeaveError(FamilyDomainError):
    """
    Un tutor principal no puede abandonar la Family mientras
    conserve relaciones PRIMARY activas.
    """

    def __init__(self):
        super().__init__(
            "El tutor principal debe transferir sus tutelas antes "
            "de abandonar la familia."
        )

class FamilyRequiresAdultMemberError(FamilyDomainError):
    """
    Una Family activa debe conservar al menos un adulto activo.
    """

    def __init__(self):
        super().__init__(
            "La familia debe conservar al menos un adulto activo."
        )

class PrimaryGuardianRequiredError(FamilyDomainError):
    """
    La operación requiere ser el tutor PRIMARY activo del menor.
    """

    def __init__(self):
        super().__init__(
            "La operación requiere ser el tutor principal activo del menor."
        )


class SecondaryGuardianRequiredError(FamilyDomainError):
    """
    La relación objetivo debe ser una tutela SECONDARY activa.
    """

    def __init__(self):
        super().__init__(
            "La relación objetivo debe ser una tutela secundaria activa."
        )

class PrimaryTransferTargetNotEligibleError(FamilyDomainError):
    """
    El destino de una transferencia PRIMARY no es elegible.
    """

    def __init__(self):
        super().__init__(
            "El nuevo tutor principal debe ser un tutor secundario "
            "activo y elegible del menor."
        )

class GuardianInvitationEligibilityError(FamilyDomainError):
    """
    El destinatario no es elegible para recibir una invitación de tutor.
    """

    def __init__(self):
        super().__init__(
            "El usuario indicado no es elegible para recibir esta invitación."
        )


class GuardianInvitationAlreadyPendingError(FamilyDomainError):
    """
    Ya existe una invitación pendiente equivalente.
    """

    def __init__(self):
        super().__init__(
            "Ya existe una invitación pendiente para este tutor y menor."
        )

class GuardianInvitationRecipientRequiredError(FamilyDomainError):
    """
    Solo el destinatario de la invitación puede resolverla.
    """

    def __init__(self):
        super().__init__(
            "Solo el destinatario puede realizar esta operación."
        )


class GuardianInvitationNotPendingError(FamilyDomainError):
    """
    La invitación ya no se encuentra pendiente.
    """

    def __init__(self):
        super().__init__(
            "La invitación ya no se encuentra pendiente."
        )


class GuardianInvitationExpiredError(FamilyDomainError):
    """
    La invitación pendiente ya expiró.
    """

    def __init__(self):
        super().__init__(
            "La invitación ha expirado."
        )


class GuardianInvitationAcceptanceConflictError(FamilyDomainError):
    """
    El estado actual de la Family o del menor impide aceptar
    la invitación.
    """

    def __init__(self):
        super().__init__(
            "La invitación no puede aceptarse en el estado actual."
        )

class GuardianMinimumRequiredError(FamilyDomainError):
    """Una salida o revocación ordinaria dejaría al menor sin doble tutela."""

    def __init__(self):
        super().__init__(
            "La operación ordinaria requiere conservar al menos dos tutores "
            "adultos vigentes y distintos, incluido un PRIMARY. "
            "Utilizá el procedimiento extraordinario si se requiere retiro inmediato."
        )
