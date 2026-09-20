"""M4.5: suspensión, revocación y reactivación de contacto adulto-menor.

Servicios internos. Todos los cambios atraviesan execute_adult_contact_operation,
que adquiere la compuerta compartida antes del lock de fila. Messaging/Families
DEBEN integrarse a esa compuerta antes de exponer estas operaciones en API.
"""

from django.db import connection
from django.utils import timezone

from modules.accounts.models import User, UserType
from modules.audit.services import record_audit_event
from modules.contacts.adult_add_decision_services import (
    _guardian_scope,
    _valid_approval_roles,
    AdultAddDecisionDenied,
)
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
    AdultContactSuspension,
    AdultContactSuspensionReason,
    AdultContactSuspensionResolution,
    AdultInvitationDecision,
)
from modules.contacts.adult_operation_services import (
    _require_uuid,
    AdultOperationInvalidError,
    execute_adult_contact_operation,
)


class AdultInterventionError(Exception):
    """Invariante de intervención no satisfecha."""


class AdultInterventionDenied(AdultInterventionError):
    """Permiso actual insuficiente."""


class AdultInterventionConflict(AdultInterventionError):
    """Transición incompatible, repetida o estado ambiguo."""


def _relationship(relationship_id, child_id, adult_id, *, for_update=False):
    qs = AdultContactRelationship.objects
    if for_update:
        qs = qs.select_for_update()
    rel = qs.select_related("source_request").filter(
        pk=relationship_id, child_id=child_id, adult_id=adult_id
    ).first()
    if rel is None or rel.source_request.family_id is None:
        raise AdultInterventionConflict("Autorización inexistente o sin familia verificable.")
    source = rel.source_request
    if (
        source.operation != AdultContactRequestOperation.ADD
        or source.status != AdultContactRequestStatus.APPROVED
        or source.child_id != child_id
        or source.adult_id != adult_id
    ):
        raise AdultInterventionConflict("Origen de la autorización inválido.")
    return rel


def _guardian(rel, actor_id):
    if not _current_family_scope(
        actor_id=actor_id,
        child_id=rel.child_id,
        family_id=rel.source_request.family_id,
    ):
        raise AdultInterventionDenied("No hay tutela vigente sobre el menor.")


def _replay_guardian(existing, relationship_id, actor_id, child_id, adult_id, result_model):
    try:
        rel = _relationship(relationship_id, child_id, adult_id)
        _guardian(rel, actor_id)
    except AdultInterventionError:
        return False
    return result_model.objects.filter(pk=existing.result_reference, relationship_id=rel.pk).exists()


def _open_episode(rel):
    episodes = list(
        AdultContactSuspension.objects.select_for_update().filter(
            relationship=rel, resolved_at__isnull=True
        )
    )
    if len(episodes) != 1:
        raise AdultInterventionConflict("Se requiere un único episodio de suspensión abierto.")
    return episodes[0]


def _pending_request(rel):
    pending = list(
        AdultContactRequest.objects.select_for_update().filter(
            relationship=rel, status=AdultContactRequestStatus.PENDING
        )
    )
    if len(pending) > 1:
        raise AdultInterventionConflict("Solicitudes pendientes ambiguas.")
    return pending[0] if pending else None


def _audit(*, operation_id, actor_id, event_type, resource_type, resource_id, rel, metadata=None):
    record_audit_event(
        operation_id=operation_id,
        actor_id=actor_id,
        event_type=event_type,
        resource_type=resource_type,
        resource_id=resource_id,
        child_id=rel.child_id,
        adult_id=rel.adult_id,
        metadata={
            "relationship_id": str(rel.pk),
            "family_id": str(rel.source_request.family_id),
            **(metadata or {}),
        },
    )


def suspend_adult_contact(*, operation_id, relationship_id, actor_id, child_id, adult_id):
    """Intervención expresa: (episode_id, replayed). Nueva intervención cancela REACTIVATE."""
    relationship_id = _require_uuid(relationship_id, "relationship_id")

    def authorize_replay(existing):
        return _replay_guardian(
            existing, relationship_id, actor_id, child_id, adult_id, AdultContactSuspension
        )

    def perform_new(current_operation_id):
        if not connection.in_atomic_block:
            raise RuntimeError("Se requiere transacción de autorización.")
        rel = _relationship(relationship_id, child_id, adult_id, for_update=True)
        _guardian(rel, actor_id)
        pending = _pending_request(rel)
        if rel.status == AdultContactRelationshipStatus.ACTIVE:
            if pending is not None:
                raise AdultInterventionConflict("La relación ACTIVE no debe tener solicitud pendiente.")
            rel.status = AdultContactRelationshipStatus.SUSPENDED
            rel.save(update_fields=["status", "updated_at"])
            episode = AdultContactSuspension.objects.create(
                relationship=rel,
                suspended_by_id=actor_id,
                reason=AdultContactSuspensionReason.INDIVIDUAL,
            )
        elif rel.status == AdultContactRelationshipStatus.SUSPENDED:
            episode = _open_episode(rel)
        else:
            raise AdultInterventionConflict("No se puede suspender una relación revocada.")

        if pending is not None and pending.operation == AdultContactRequestOperation.REACTIVATE:
            pending.status = AdultContactRequestStatus.CANCELLED
            pending.resolved_at = timezone.now()
            pending.save(update_fields=["status", "resolved_at", "updated_at"])
            _audit(
                operation_id=current_operation_id, actor_id=actor_id,
                event_type="adult_contact.reactivation_invalidated",
                resource_type="adult_contact_request", resource_id=pending.pk, rel=rel,
                metadata={"reason": "new_suspension"},
            )
        _audit(
            operation_id=current_operation_id, actor_id=actor_id,
            event_type="adult_contact.suspended", resource_type="adult_contact_suspension",
            resource_id=episode.pk, rel=rel,
            metadata={"intervention": "explicit"},
        )
        return episode.pk

    return execute_adult_contact_operation(
        operation_id=operation_id, actor_id=actor_id, child_id=child_id,
        adult_id=adult_id, operation_type="ADULT_CONTACT_SUSPEND",
        parameters={"relationship_id": str(relationship_id)},
        authorize_replay=authorize_replay, perform_new=perform_new,
    )


def _start_request(*, operation_id, relationship_id, actor_id, child_id, adult_id, kind):
    relationship_id = _require_uuid(relationship_id, "relationship_id")
    if kind not in (AdultContactRequestOperation.REVOKE, AdultContactRequestOperation.REACTIVATE):
        raise AdultOperationInvalidError("Operación administrativa inválida.")

    def authorize_replay(existing):
        try:
            rel = _relationship(relationship_id, child_id, adult_id)
            _guardian(rel, actor_id)
        except AdultInterventionError:
            return False
        return AdultContactRequest.objects.filter(
            pk=existing.result_reference, relationship_id=rel.pk,
            operation=kind, requested_by_id=actor_id,
        ).exists()

    def perform_new(current_operation_id):
        if not connection.in_atomic_block:
            raise RuntimeError("Se requiere transacción de autorización.")
        rel = _relationship(relationship_id, child_id, adult_id, for_update=True)
        _guardian(rel, actor_id)
        if _pending_request(rel) is not None:
            raise AdultInterventionConflict("Ya existe una intervención pendiente sobre la relación.")
        if kind == AdultContactRequestOperation.REVOKE:
            if rel.status == AdultContactRelationshipStatus.ACTIVE:
                rel.status = AdultContactRelationshipStatus.SUSPENDED
                rel.save(update_fields=["status", "updated_at"])
                AdultContactSuspension.objects.create(
                    relationship=rel, suspended_by_id=actor_id,
                    reason=AdultContactSuspensionReason.REVOKE_REQUEST,
                )
            elif rel.status == AdultContactRelationshipStatus.SUSPENDED:
                _open_episode(rel)
            else:
                raise AdultInterventionConflict("Una relación revocada no admite REVOKE nuevo.")
        else:
            if rel.status != AdultContactRelationshipStatus.SUSPENDED:
                raise AdultInterventionConflict("REACTIVATE requiere relación suspendida.")
            _open_episode(rel)
            if not _has_double_guardianship(
                child_id=rel.child_id, family_id=rel.source_request.family_id
            ):
                raise AdultInterventionDenied("REACTIVATE requiere doble tutela vigente.")
            if AdultCommunicationRestriction.objects.filter(
                child_id=rel.child_id, adult_id=rel.adult_id, resolved_at__isnull=True
            ).exists():
                raise AdultInterventionConflict("Restricción persistente abierta.")
        request = AdultContactRequest.objects.create(
            family_id=rel.source_request.family_id,
            child_id=child_id, adult_id=adult_id, relationship=rel,
            requested_by_id=actor_id, operation=kind,
            status=AdultContactRequestStatus.PENDING,
            adult_decision=AdultInvitationDecision.NOT_REQUIRED,
        )
        _audit(
            operation_id=current_operation_id, actor_id=actor_id,
            event_type=("adult_contact.revoke_requested" if kind == AdultContactRequestOperation.REVOKE
                        else "adult_contact.reactivate_requested"),
            resource_type="adult_contact_request", resource_id=request.pk, rel=rel,
        )
        return request.pk

    return execute_adult_contact_operation(
        operation_id=operation_id, actor_id=actor_id, child_id=child_id,
        adult_id=adult_id,
        operation_type=("ADULT_CONTACT_REVOKE_CREATE" if kind == AdultContactRequestOperation.REVOKE
                        else "ADULT_CONTACT_REACTIVATE_CREATE"),
        parameters={"relationship_id": str(relationship_id)},
        authorize_replay=authorize_replay, perform_new=perform_new,
    )


def request_adult_contact_revoke(*, operation_id, relationship_id, actor_id, child_id, adult_id):
    """Inicio REVOKE (suspensión inmediata); retorna (request_id, replayed)."""
    return _start_request(
        operation_id=operation_id, relationship_id=relationship_id, actor_id=actor_id,
        child_id=child_id, adult_id=adult_id, kind=AdultContactRequestOperation.REVOKE,
    )


def request_adult_contact_reactivate(*, operation_id, relationship_id, actor_id, child_id, adult_id):
    """Inicio REACTIVATE; retorna (request_id, replayed)."""
    return _start_request(
        operation_id=operation_id, relationship_id=relationship_id, actor_id=actor_id,
        child_id=child_id, adult_id=adult_id, kind=AdultContactRequestOperation.REACTIVATE,
    )


def decide_adult_contact_intervention(
    *, operation_id, request_id, actor_id, child_id, adult_id, decision
):
    """Decisión de tutor sobre REVOKE/REACTIVATE; retorna (request_id, replayed)."""
    request_id = _require_uuid(request_id, "request_id")
    if not isinstance(decision, str) or decision not in (
        AdultContactApprovalDecision.APPROVED, AdultContactApprovalDecision.REJECTED
    ):
        raise AdultOperationInvalidError("Decisión inválida.")

    def authorize_replay(existing):
        request = AdultContactRequest.objects.select_related(
            "relationship", "relationship__source_request"
        ).filter(pk=request_id, child_id=child_id, adult_id=adult_id).first()
        if request is None or request.relationship_id is None:
            return False
        try:
            rel = _relationship(request.relationship_id, child_id, adult_id)
            _guardian(rel, actor_id)
        except AdultInterventionError:
            return False
        return (
            existing.result_reference == request.pk
            and request.operation in (
                AdultContactRequestOperation.REVOKE, AdultContactRequestOperation.REACTIVATE
            )
            and AdultContactApproval.objects.filter(
                request=request, guardian_id=actor_id, decision=decision
            ).exists()
        )

    def perform_new(current_operation_id):
        if not connection.in_atomic_block:
            raise RuntimeError("Se requiere transacción de autorización.")
        request = AdultContactRequest.objects.select_for_update().filter(
            pk=request_id, child_id=child_id, adult_id=adult_id,
            operation__in=[AdultContactRequestOperation.REVOKE, AdultContactRequestOperation.REACTIVATE],
        ).first()
        if request is None or request.relationship_id is None:
            raise AdultInterventionConflict("Solicitud de intervención inexistente.")
        rel = _relationship(request.relationship_id, child_id, adult_id, for_update=True)
        if request.family_id is None or request.family_id != rel.source_request.family_id:
            raise AdultInterventionConflict("Familia de origen inconsistente.")
        try:
            guardianship = _guardian_scope(request, actor_id)
        except AdultAddDecisionDenied as exc:
            raise AdultInterventionDenied("Tutela actual insuficiente.") from exc
        if request.status != AdultContactRequestStatus.PENDING:
            raise AdultInterventionConflict("La solicitud ya fue resuelta o invalidada.")
        if rel.status != AdultContactRelationshipStatus.SUSPENDED:
            raise AdultInterventionConflict("La autorización no está suspendida.")
        episode = _open_episode(rel)
        if AdultContactApproval.objects.filter(request=request, guardian_id=actor_id).exists():
            raise AdultInterventionConflict("El tutor ya decidió sobre esta solicitud.")
        approval = AdultContactApproval.objects.create(
            request=request, guardian_id=actor_id,
            guardian_relationship=guardianship,
            guardian_role_at_decision=guardianship.role,
            decision=decision,
        )
        _audit(
            operation_id=current_operation_id, actor_id=actor_id,
            event_type="adult_contact.intervention_decided",
            resource_type="adult_contact_approval", resource_id=approval.pk, rel=rel,
            metadata={"request_id": str(request.pk), "operation": request.operation,
                      "decision": decision, "guardian_role": guardianship.role},
        )
        if decision == AdultContactApprovalDecision.REJECTED:
            request.status = AdultContactRequestStatus.REJECTED
            request.resolved_at = timezone.now()
            request.save(update_fields=["status", "resolved_at", "updated_at"])
            return request.pk
        if not (
            _has_double_guardianship(child_id=child_id, family_id=request.family_id)
            and _valid_approval_roles(request)
        ):
            return request.pk
        now = timezone.now()
        if request.operation == AdultContactRequestOperation.REVOKE:
            if AdultCommunicationRestriction.objects.filter(
                child_id=child_id, adult_id=adult_id, resolved_at__isnull=True
            ).exists():
                raise AdultInterventionConflict("Ya existe una restricción persistente sobre la pareja.")
            rel.status = AdultContactRelationshipStatus.REVOKED
            rel.revoked_at = now
            rel.save(update_fields=["status", "revoked_at", "updated_at"])
            episode.resolved_at = now
            episode.resolution = AdultContactSuspensionResolution.REVOKED
            episode.save(update_fields=["resolved_at", "resolution"])
            AdultCommunicationRestriction.objects.create(
                child_id=child_id, adult_id=adult_id, source_relationship=rel
            )
            event_type = "adult_contact.revoked"
        else:
            if AdultCommunicationRestriction.objects.filter(
                child_id=child_id, adult_id=adult_id, resolved_at__isnull=True
            ).exists():
                raise AdultInterventionConflict("No puede reactivar con restricción abierta.")
            if not User.objects.filter(
                pk=adult_id, user_type=UserType.ADULT, is_active=True
            ).exists():
                return request.pk  # espera cuenta adulta activa; no reactivar
            rel.status = AdultContactRelationshipStatus.ACTIVE
            rel.save(update_fields=["status", "updated_at"])
            episode.resolved_at = now
            episode.resolution = AdultContactSuspensionResolution.REACTIVATED
            episode.save(update_fields=["resolved_at", "resolution"])
            event_type = "adult_contact.reactivated"
        request.status = AdultContactRequestStatus.APPROVED
        request.resolved_at = now
        request.save(update_fields=["status", "resolved_at", "updated_at"])
        _audit(
            operation_id=current_operation_id, actor_id=actor_id,
            event_type=event_type, resource_type="adult_contact_relationship",
            resource_id=rel.pk, rel=rel, metadata={"request_id": str(request.pk)},
        )
        return request.pk

    return execute_adult_contact_operation(
        operation_id=operation_id, actor_id=actor_id, child_id=child_id,
        adult_id=adult_id, operation_type="ADULT_CONTACT_INTERVENTION_DECISION",
        parameters={"request_id": str(request_id), "decision": decision},
        authorize_replay=authorize_replay, perform_new=perform_new,
    )
