"""
Servicio de creacion de solicitudes ADD para Contacts M4.5.

Inicia la incorporacion de un adulto autorizado.
No crea una autorizacion efectiva ni habilita
la comunicacion entre el menor y el adulto.

Utiliza la compuerta transaccional compartida,
la idempotencia administrativa y Audit.
"""

import uuid

from django.db import connection

from modules.accounts.models import User, UserType

from modules.families.models import (
    FamilyMembership,
    FamilyStatus,
    GuardianRelationship,
    GuardianRole,
    MembershipStatus,
    RelationshipStatus,
)

from modules.contacts.adult_models import (
    AdultContactRequest,
    AdultContactRequestOperation,
    AdultContactRequestStatus,
    AdultContactRelationship,
    AdultContactRelationshipStatus,
    AdultInvitationDecision,
)

from modules.contacts.adult_operation_services import (
    AdultOperationInvalidError,
    execute_adult_contact_operation,
)

from modules.audit.services import record_audit_event


class AdultAddError(Exception):
    """Error funcional de incorporacion de adultos."""


class AdultAddContextError(AdultAddError):
    """Contexto familiar o tutela del solicitante invalida."""


class AdultAddInvalidTargetError(AdultAddError):
    """El adulto invitado no cumple las condiciones requeridas."""


class AdultAddAlreadyPendingError(AdultAddError):
    """Ya existe una solicitud ADD pendiente."""


class AdultAddExistingRelationshipError(AdultAddError):
    """La pareja ya posee una autorizacion no revocada."""


def _require_family_uuid(family_id):
    """
    Exige un UUID explicito para el contexto familiar.
    """

    if (
        not isinstance(family_id, uuid.UUID)
        or family_id.int == 0
    ):
        raise AdultOperationInvalidError(
            "family_id debe ser un UUID valido y no nulo."
        )

    return family_id


def _current_family_scope(
    *,
    actor_id,
    child_id,
    family_id,
):
    """
    Comprueba la tutela y la pertenencia familiar actuales.

    La membresia familiar por si sola no concede
    permisos de tutela sobre el menor.
    """

    child_is_active = User.objects.filter(
        pk=child_id,
        user_type=UserType.CHILD,
        is_active=True,
    ).exists()

    if not child_is_active:
        return False

    actor_is_active = User.objects.filter(
        pk=actor_id,
        user_type=UserType.ADULT,
        is_active=True,
    ).exists()

    if not actor_is_active:
        return False

    # Para esta primera implementacion exigimos
    # un unico contexto familiar activo del menor.
    #
    # No combinamos tutelas de distintas familias.

    active_family_ids = list(
        FamilyMembership.objects.filter(
            user_id=child_id,
            status=MembershipStatus.ACTIVE,
            family__status=FamilyStatus.ACTIVE,
        )
        .values_list("family_id", flat=True)
        .distinct()
    )

    if (
        len(active_family_ids) != 1
        or active_family_ids[0] != family_id
    ):
        return False

    # El solicitante debe ser miembro activo
    # de la misma familia.

    actor_is_member = (
        FamilyMembership.objects.filter(
            family_id=family_id,
            user_id=actor_id,
            status=MembershipStatus.ACTIVE,
        ).exists()
    )

    if not actor_is_member:
        return False

    # Ademas, debe conservar una tutela activa
    # PRIMARY o SECONDARY sobre este menor.

    return GuardianRelationship.objects.filter(
        family_id=family_id,
        guardian_id=actor_id,
        child_id=child_id,
        status=RelationshipStatus.ACTIVE,
        role__in=[
            "PRIMARY",
            "SECONDARY",
        ],
    ).exists()


def _has_double_guardianship(
    *,
    child_id,
    family_id,
):
    """
    Comprueba que el menor posea doble tutela vigente.

    Requiere un PRIMARY y al menos un SECONDARY
    distintos dentro de la misma familia.

    Ambas cuentas adultas y sus membresias familiares
    deben encontrarse activas.

    Debe invocarse dentro de la compuerta compartida
    para las operaciones administrativas nuevas.
    """

    current_guardians = (
        GuardianRelationship.objects.filter(
            family_id=family_id,
            child_id=child_id,
            status=RelationshipStatus.ACTIVE,
            family__status=FamilyStatus.ACTIVE,
            guardian__user_type=UserType.ADULT,
            guardian__is_active=True,
            guardian__family_memberships__family_id=family_id,
            guardian__family_memberships__status=MembershipStatus.ACTIVE,
            role__in=[
                GuardianRole.PRIMARY,
                GuardianRole.SECONDARY,
            ],
        )
        .values_list(
            "guardian_id",
            "role",
        )
        .distinct()
    )

    primary_ids = set()
    secondary_ids = set()

    for guardian_id, role in current_guardians:

        if role == GuardianRole.PRIMARY:
            primary_ids.add(guardian_id)

        elif role == GuardianRole.SECONDARY:
            secondary_ids.add(guardian_id)

    return any(
        primary_id != secondary_id
        for primary_id in primary_ids
        for secondary_id in secondary_ids
    )


def create_adult_contact_request(
    *,
    operation_id,
    actor_id,
    child_id,
    adult_id,
    family_id,
):
    """
    Inicia una solicitud ADD de adulto autorizado.

    Retorna:
        (request_id, replayed)

    La creacion de una solicitud no concede
    autorizacion efectiva de comunicacion.
    """

    family_id = _require_family_uuid(
        family_id,
    )

    def authorize_replay(existing_operation):
        """
        Recupera una solicitud historica solamente
        si el solicitante conserva autoridad actual
        sobre el menor.
        """

        if not _current_family_scope(
            actor_id=actor_id,
            child_id=child_id,
            family_id=family_id,
        ):
            return False

        return AdultContactRequest.objects.filter(
            pk=existing_operation.result_reference,
            family_id=family_id,
            child_id=child_id,
            adult_id=adult_id,
            requested_by_id=actor_id,
            operation=AdultContactRequestOperation.ADD,
        ).exists()

    def perform_new(current_operation_id):
        """
        Crea la solicitud y registra Audit dentro
        de la misma transaccion administrativa.
        """

        if not connection.in_atomic_block:
            raise RuntimeError(
                "ADD requiere una transaccion activa."
            )

        # Revalidar la autoridad del solicitante
        # despues de adquirir la compuerta.

        if not _current_family_scope(
            actor_id=actor_id,
            child_id=child_id,
            family_id=family_id,
        ):
            raise AdultAddContextError(
                "El solicitante no posee tutela vigente "
                "sobre el menor en la familia indicada."
            )

        # Una nueva incorporacion requiere doble tutela
        # vigente en el contexto familiar de origen.
        #
        # La gracia extraordinaria con un unico tutor
        # no habilita nuevas solicitudes ADD.

        if not _has_double_guardianship(
            child_id=child_id,
            family_id=family_id,
        ):
            raise AdultAddContextError(
                "La incorporacion requiere un PRIMARY "
                "y un SECONDARY vigentes y distintos "
                "dentro de la misma familia."
            )

        # El destinatario debe ser un adulto activo.

        adult_is_active = User.objects.filter(
            pk=adult_id,
            user_type=UserType.ADULT,
            is_active=True,
        ).exists()

        if not adult_is_active:
            raise AdultAddInvalidTargetError(
                "El destinatario debe ser "
                "una cuenta adulta activa."
            )

        # ADD no reemplaza una autorizacion existente
        # ACTIVE o SUSPENDED.

        existing_relationship = (
            AdultContactRelationship.objects.filter(
                child_id=child_id,
                adult_id=adult_id,
                status__in=[
                    AdultContactRelationshipStatus.ACTIVE,
                    AdultContactRelationshipStatus.SUSPENDED,
                ],
            ).exists()
        )

        if existing_relationship:
            raise AdultAddExistingRelationshipError(
                "La pareja ya posee una autorizacion "
                "de contacto no revocada."
            )

        # No crear otra solicitud ADD pendiente
        # para la misma pareja menor-adulto.

        pending_add = (
            AdultContactRequest.objects.filter(
                child_id=child_id,
                adult_id=adult_id,
                operation=AdultContactRequestOperation.ADD,
                status=AdultContactRequestStatus.PENDING,
            ).exists()
        )

        if pending_add:
            raise AdultAddAlreadyPendingError(
                "Ya existe una solicitud ADD pendiente "
                "para esta pareja."
            )

        # Crear el procedimiento administrativo.
        #
        # Todavia no existe una autorizacion efectiva.

        request = AdultContactRequest.objects.create(
            family_id=family_id,
            child_id=child_id,
            adult_id=adult_id,
            requested_by_id=actor_id,
            operation=AdultContactRequestOperation.ADD,
            status=AdultContactRequestStatus.PENDING,
            adult_decision=AdultInvitationDecision.PENDING,
        )

        # Registrar el evento dentro de la misma
        # transaccion que la solicitud y la idempotencia.

        record_audit_event(
            operation_id=current_operation_id,
            actor_id=actor_id,
            event_type="adult_contact.add_requested",
            resource_type="adult_contact_request",
            resource_id=request.pk,
            child_id=child_id,
            adult_id=adult_id,
            metadata={
                "family_id": str(family_id),
                "operation": "ADD",
            },
        )

        return request.pk

    # El UUID administrativo y el contexto familiar
    # forman parte del contrato de idempotencia.

    return execute_adult_contact_operation(
        operation_id=operation_id,
        actor_id=actor_id,
        child_id=child_id,
        adult_id=adult_id,
        operation_type="ADULT_CONTACT_ADD_CREATE",
        parameters={
            "family_id": str(family_id),
        },
        authorize_replay=authorize_replay,
        perform_new=perform_new,
    )
