"""Decisiones administrativas y activacion ADD de M4.5 (servicios internos).

Todas las modificaciones se procesan en la compuerta global mediante
execute_adult_contact_operation; Messaging todavia NO consume estas relaciones.
"""

from django.db import connection
from django.utils import timezone

from modules.accounts.models import User, UserType
from modules.audit.services import record_audit_event
from modules.contacts.adult_add_services import (
    _current_family_scope,
    _has_double_guardianship,
)
from modules.contacts.adult_models import (
    AdultCommunicationRestriction,
    AdultContactApproval,
    AdultContactApprovalDecision,
    AdultContactRelationship,
    AdultContactRelationshipStatus,
    AdultContactRequest,
    AdultContactRequestOperation,
    AdultContactRequestStatus,
    AdultInvitationDecision,
)
from modules.contacts.adult_operation_services import (
    AdultOperationInvalidError,
    _require_uuid,
    execute_adult_contact_operation,
)
from modules.families.models import (
    FamilyMembership,
    FamilyStatus,
    GuardianRelationship,
    GuardianRole,
    MembershipStatus,
    RelationshipStatus,
)


class AdultAddDecisionError(Exception):
    """Transicion ADD no autorizada o inconsistente."""


class AdultAddDecisionDenied(AdultAddDecisionError):
    """El actor no conserva el permiso exigido por la intervencion."""


class AdultAddDecisionConflict(AdultAddDecisionError):
    """La solicitud ya se resolvio o la decision ya fue registrada."""


class AdultAddDecisionContextError(AdultAddDecisionError):
    """El contexto actual no permite completar la incorporacion."""


def _require_decision(value, allowed):
    if value not in allowed or not isinstance(value, str):
        raise AdultOperationInvalidError("Decision administrativa invalida.")
    return value


def _get_request(request_id, child_id, adult_id, *, for_update=False):
    qs = AdultContactRequest.objects
    if for_update:
        qs = qs.select_for_update()
    request = qs.filter(
        pk=request_id,
        child_id=child_id,
        adult_id=adult_id,
        operation=AdultContactRequestOperation.ADD,
    ).first()
    if request is None or request.family_id is None:
        raise AdultAddDecisionContextError(
            "Solicitud ADD inexistente o sin familia de origen verificable."
        )
    return request


def _guardian_scope(request, actor_id):
    """Devuelve la tutela actual del actor en la familia de ORIGEN."""
    if not _current_family_scope(
        actor_id=actor_id,
        child_id=request.child_id,
        family_id=request.family_id,
    ):
        raise AdultAddDecisionDenied("La tutela actual no autoriza esta decision.")

    relationships = list(
        GuardianRelationship.objects.filter(
            family_id=request.family_id,
            child_id=request.child_id,
            guardian_id=actor_id,
            status=RelationshipStatus.ACTIVE,
            role__in=[GuardianRole.PRIMARY, GuardianRole.SECONDARY],
        ).order_by("pk")
    )
    # No seleccionar silenciosamente una tutela ambigua.
    if len(relationships) != 1:
        raise AdultAddDecisionContextError("Tutela vigente inexistente o ambigua.")
    return relationships[0]


def _valid_approval_roles(request):
    """Revalida identidad, rol historico y rol ACTUAL de cada aprobacion."""
    approved = AdultContactApproval.objects.filter(
        request=request,
        decision=AdultContactApprovalDecision.APPROVED,
        guardian_relationship__family_id=request.family_id,
        guardian_relationship__child_id=request.child_id,
        guardian_relationship__guardian_id__isnull=False,
        guardian_relationship__status=RelationshipStatus.ACTIVE,
        guardian_relationship__guardian__user_type=UserType.ADULT,
        guardian_relationship__guardian__is_active=True,
        guardian_relationship__family__status=FamilyStatus.ACTIVE,
    ).select_related("guardian_relationship")

    primary_ids = set()
    secondary_ids = set()
    for approval in approved:
        rel = approval.guardian_relationship
        # No tomar decisiones heredadas sin snapshot ni cambiar el rol de
        # una aprobacion si Families modifica el rol de su relacion.
        if (
            approval.guardian_id != rel.guardian_id
            or approval.guardian_role_at_decision != rel.role
            or approval.guardian_role_at_decision not in (
                GuardianRole.PRIMARY, GuardianRole.SECONDARY
            )
        ):
            continue
        if not _current_family_scope(
            actor_id=approval.guardian_id,
            child_id=request.child_id,
            family_id=request.family_id,
        ):
            continue
        if approval.guardian_role_at_decision == GuardianRole.PRIMARY:
            primary_ids.add(approval.guardian_id)
        else:
            secondary_ids.add(approval.guardian_id)
    return any(a != b for a in primary_ids for b in secondary_ids)


def _finalize_if_ready(request, *, operation_id, actor_id):
    """Resuelve ADD en la misma transaccion que registra la ultima decision.

    False implica PENDING; True implica APPROVED y una nueva relacion ACTIVE.
    """
    if request.status != AdultContactRequestStatus.PENDING:
        raise AdultAddDecisionConflict("La solicitud ya no esta pendiente.")
    if request.adult_decision != AdultInvitationDecision.ACCEPTED:
        return False
    if not _has_double_guardianship(
        child_id=request.child_id, family_id=request.family_id
    ) or not _valid_approval_roles(request):
        return False
    if not User.objects.filter(
        pk=request.adult_id, user_type=UserType.ADULT, is_active=True
    ).exists():
        return False
    if AdultContactRelationship.objects.filter(
        child_id=request.child_id,
        adult_id=request.adult_id,
        status__in=[
            AdultContactRelationshipStatus.ACTIVE,
            AdultContactRelationshipStatus.SUSPENDED,
        ],
    ).exists():
        raise AdultAddDecisionConflict("Ya existe otra autorizacion no revocada.")
    # No levantar una restriccion persistente de un contacto revocado sin
    # comprobar su causalidad y las otras restricciones independientes.
    # La nueva incorporacion tras REVOKED necesita su servicio especifico.
    if AdultCommunicationRestriction.objects.filter(
        child_id=request.child_id,
        adult_id=request.adult_id,
        resolved_at__isnull=True,
    ).exists():
        return False

    now = timezone.now()
    request.status = AdultContactRequestStatus.APPROVED
    request.resolved_at = now
    request.save(update_fields=["status", "resolved_at", "updated_at"])
    relationship = AdultContactRelationship.objects.create(
        child_id=request.child_id,
        adult_id=request.adult_id,
        source_request=request,
        status=AdultContactRelationshipStatus.ACTIVE,
    )
    record_audit_event(
        operation_id=operation_id,
        actor_id=actor_id,
        event_type="adult_contact.add_activated",
        resource_type="adult_contact_relationship",
        resource_id=relationship.pk,
        child_id=request.child_id,
        adult_id=request.adult_id,
        metadata={
            "request_id": str(request.pk),
            "family_id": str(request.family_id),
        },
    )
    return True


def decide_adult_contact_guardian(
    *, operation_id, request_id, actor_id, child_id, adult_id, decision
):
    """Aprueba o rechaza ADD por tutor; resultado (request_id, replayed).

    Cada intervencion requiere un UUID propio. Rechazo actual es terminal;
    aprobaciones historicas se conservan pero se revalidan al activar.
    """
    request_id = _require_uuid(request_id, "request_id")
    decision = _require_decision(
        decision,
        (AdultContactApprovalDecision.APPROVED, AdultContactApprovalDecision.REJECTED),
    )

    def authorize_replay(existing):
        try:
            request = _get_request(request_id, child_id, adult_id)
            if existing.result_reference != request.pk:
                return False
            _guardian_scope(request, actor_id)
            return AdultContactApproval.objects.filter(
                request=request, guardian_id=actor_id, decision=decision
            ).exists()
        except AdultAddDecisionError:
            return False

    def perform_new(current_operation_id):
        if not connection.in_atomic_block:
            raise RuntimeError("La decision requiere transaccion exterior.")
        request = _get_request(request_id, child_id, adult_id, for_update=True)
        rel = _guardian_scope(request, actor_id)
        if request.status != AdultContactRequestStatus.PENDING:
            raise AdultAddDecisionConflict("La solicitud ya fue resuelta.")
        if AdultContactApproval.objects.filter(
            request=request, guardian_id=actor_id
        ).exists():
            raise AdultAddDecisionConflict("Este tutor ya intervino en la solicitud.")
        approval = AdultContactApproval.objects.create(
            request=request,
            guardian_id=actor_id,
            guardian_relationship=rel,
            guardian_role_at_decision=rel.role,
            decision=decision,
        )
        record_audit_event(
            operation_id=current_operation_id,
            actor_id=actor_id,
            event_type="adult_contact.guardian_decided",
            resource_type="adult_contact_approval",
            resource_id=approval.pk,
            child_id=child_id,
            adult_id=adult_id,
            metadata={
                "request_id": str(request.pk),
                "family_id": str(request.family_id),
                "decision": decision,
                "guardian_role": rel.role,
                "guardian_relationship_id": str(rel.pk),
            },
        )
        if decision == AdultContactApprovalDecision.REJECTED:
            request.status = AdultContactRequestStatus.REJECTED
            request.resolved_at = timezone.now()
            request.save(update_fields=["status", "resolved_at", "updated_at"])
        else:
            _finalize_if_ready(
                request, operation_id=current_operation_id, actor_id=actor_id
            )
        return request.pk

    return execute_adult_contact_operation(
        operation_id=operation_id,
        actor_id=actor_id,
        child_id=child_id,
        adult_id=adult_id,
        operation_type="ADULT_CONTACT_ADD_GUARDIAN_DECISION",
        parameters={"request_id": str(request_id), "decision": decision},
        authorize_replay=authorize_replay,
        perform_new=perform_new,
    )


def decide_adult_contact_invitation(
    *, operation_id, request_id, actor_id, child_id, adult_id, decision
):
    """Aceptacion o rechazo por el adulto invitado (request_id, replayed)."""
    request_id = _require_uuid(request_id, "request_id")
    decision = _require_decision(
        decision, (AdultInvitationDecision.ACCEPTED, AdultInvitationDecision.REJECTED)
    )

    def authorize_replay(existing):
        try:
            request = _get_request(request_id, child_id, adult_id)
        except AdultAddDecisionError:
            return False
        # El invitado conserva acceso a su propia decision, no recibe
        # visibilidad de tutelas o mensajes por esa razon.
        return (
            existing.result_reference == request.pk
            and actor_id == request.adult_id
            and request.adult_decision == decision
        )

    def perform_new(current_operation_id):
        if not connection.in_atomic_block:
            raise RuntimeError("La decision requiere transaccion exterior.")
        request = _get_request(request_id, child_id, adult_id, for_update=True)
        if actor_id != request.adult_id:
            raise AdultAddDecisionDenied("Solo el adulto invitado puede responder.")
        if request.status != AdultContactRequestStatus.PENDING:
            raise AdultAddDecisionConflict("La solicitud ya fue resuelta.")
        if request.adult_decision != AdultInvitationDecision.PENDING:
            raise AdultAddDecisionConflict("La invitacion ya fue respondida.")
        request.adult_decision = decision
        request.adult_decided_at = timezone.now()
        if decision == AdultInvitationDecision.REJECTED:
            request.status = AdultContactRequestStatus.REJECTED
            request.resolved_at = request.adult_decided_at
            request.save(update_fields=[
                "adult_decision", "adult_decided_at", "status", "resolved_at", "updated_at"
            ])
        else:
            request.save(update_fields=["adult_decision", "adult_decided_at", "updated_at"])
        record_audit_event(
            operation_id=current_operation_id,
            actor_id=actor_id,
            event_type="adult_contact.invitation_decided",
            resource_type="adult_contact_request",
            resource_id=request.pk,
            child_id=child_id,
            adult_id=adult_id,
            metadata={
                "family_id": str(request.family_id),
                "decision": decision,
            },
        )
        if decision == AdultInvitationDecision.ACCEPTED:
            _finalize_if_ready(
                request, operation_id=current_operation_id, actor_id=actor_id
            )
        return request.pk

    return execute_adult_contact_operation(
        operation_id=operation_id,
        actor_id=actor_id,
        child_id=child_id,
        adult_id=adult_id,
        operation_type="ADULT_CONTACT_ADD_INVITATION_DECISION",
        parameters={"request_id": str(request_id), "decision": decision},
        authorize_replay=authorize_replay,
        perform_new=perform_new,
    )
