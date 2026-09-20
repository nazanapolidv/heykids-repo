"""M4.5.16B — Intervención extraordinaria interna, NO exponer como API.

El procedimiento de protección frente a abuso y recuperación de una cuenta sin
ningún tutor no está cerrado: no añadir rutas públicas ni usar en staging.
La compuerta de autorización se adquiere antes de cualquier bloqueo de negocio.
"""

import uuid
from datetime import timedelta

from django.db import connection
from django.utils import timezone

from modules.accounts.models import User, UserType
from modules.audit.services import record_audit_event
from modules.contacts.adult_models import (
    AdultContactRelationship, AdultContactRelationshipStatus,
    AdultContactRequest, AdultContactRequestOperation,
    AdultContactRequestStatus, AdultContactSuspension,
    AdultContactSuspensionReason,
)
from modules.families.authorization import family_authorization_transaction
from modules.families.models import (
    Family, FamilyStatus, FamilyMembership, MembershipStatus,
    GuardianRelationship, GuardianRole, RelationshipStatus,
    GuardianReplacementGrace, GuardianGraceStatus,
    FamilyExtraordinaryRevocation,
)


class ExtraordinaryRevocationError(Exception):
    pass


class ExtraordinaryRevocationDenied(ExtraordinaryRevocationError):
    pass


class ExtraordinaryRevocationConflict(ExtraordinaryRevocationError):
    pass


def _uuid(value, name):
    if not isinstance(value, uuid.UUID) or not value.int:
        raise ExtraordinaryRevocationConflict(f"{name} debe ser UUID explícito no nulo.")
    return value


def _eligible(family_id, child_id):
    """Recalcular SIEMPRE dentro de la compuerta compartida."""
    return list(
        GuardianRelationship.objects.select_related("guardian").filter(
            family_id=family_id, child_id=child_id,
            status=RelationshipStatus.ACTIVE,
            guardian__user_type=UserType.ADULT,
            guardian__is_active=True,
            guardian__family_memberships__family_id=family_id,
            guardian__family_memberships__status=MembershipStatus.ACTIVE,
        ).distinct().order_by("created_at", "id")
    )


def _require_child_context(family_id, child_id):
    if not Family.objects.filter(pk=family_id, status=FamilyStatus.ACTIVE).exists():
        raise ExtraordinaryRevocationDenied("Familia inactiva.")
    if not User.objects.filter(pk=child_id, user_type=UserType.CHILD, is_active=True).exists():
        raise ExtraordinaryRevocationDenied("Menor inactivo o inexistente.")
    active_families = FamilyMembership.objects.filter(
        user_id=child_id, status=MembershipStatus.ACTIVE,
        family__status=FamilyStatus.ACTIVE,
    ).values_list("family_id", flat=True)
    if list(active_families) != [family_id]:
        raise ExtraordinaryRevocationDenied("El menor requiere un único contexto familiar vigente.")


def _refresh_grace_locked(child_id, family_id, guardians, now):
    """Resuelve o expira la gracia; nunca borra ni concede una segunda."""
    grace = GuardianReplacementGrace.objects.select_for_update().filter(child_id=child_id).first()
    if grace is None or grace.status != GuardianGraceStatus.ACTIVE:
        return grace
    if now >= grace.expires_at:
        grace.status = GuardianGraceStatus.EXPIRED
        grace.resolved_at = now
    elif len(guardians) >= 2 and any(g.role == GuardianRole.PRIMARY for g in guardians):
        grace.status = GuardianGraceStatus.RESOLVED
        grace.resolved_at = now
    else:
        return grace
    grace.save(update_fields=["status", "resolved_at"])
    return grace


def refresh_guardian_grace_after_replacement(*, family_id, child_id):
    """Helper interno; invocar dentro de family_authorization_transaction()."""
    if not connection.in_atomic_block:
        raise RuntimeError("Se requiere la compuerta de autorización previa.")
    guardians = _eligible(family_id, child_id)
    return _refresh_grace_locked(child_id, family_id, guardians, timezone.now())


def _suspend_parallel_contact(*, family_id, child_id, target_id, actor_id, operation_id, now):
    """Retira la vía paralela en el MISMO COMMIT de la revocación de tutela."""
    relationships = list(
        AdultContactRelationship.objects.select_for_update().select_related("source_request")
        .filter(child_id=child_id, adult_id=target_id,
                status__in=[AdultContactRelationshipStatus.ACTIVE,
                            AdultContactRelationshipStatus.SUSPENDED])
    )
    if len(relationships) > 1:
        raise ExtraordinaryRevocationConflict("Más de una autorización no revocada.")
    for rel in relationships:
        if rel.source_request.family_id != family_id:
            raise ExtraordinaryRevocationConflict("Contacto paralelo sin familia verificable.")
        episodes = list(AdultContactSuspension.objects.select_for_update().filter(
            relationship=rel, resolved_at__isnull=True,
        ))
        if rel.status == AdultContactRelationshipStatus.ACTIVE:
            if episodes:
                raise ExtraordinaryRevocationConflict("Autorización activa con suspensión abierta.")
            rel.status = AdultContactRelationshipStatus.SUSPENDED
            rel.save(update_fields=["status", "updated_at"])
            episode = AdultContactSuspension.objects.create(
                relationship=rel, suspended_by_id=actor_id,
                reason=AdultContactSuspensionReason.GUARDIAN_REVOCATION,
            )
        elif len(episodes) == 1:
            episode = episodes[0]
        else:
            raise ExtraordinaryRevocationConflict("Suspensión de contacto inconsistente.")
        pending = list(AdultContactRequest.objects.select_for_update().filter(
            relationship=rel, status=AdultContactRequestStatus.PENDING,
        ))
        if len(pending) > 1:
            raise ExtraordinaryRevocationConflict("Solicitudes paralelas ambiguas.")
        if pending and pending[0].operation == AdultContactRequestOperation.REACTIVATE:
            request = pending[0]
            request.status = AdultContactRequestStatus.CANCELLED
            request.resolved_at = now
            request.save(update_fields=["status", "resolved_at", "updated_at"])
            record_audit_event(
                operation_id=operation_id, actor_id=actor_id,
                event_type="family.parallel_reactivation_invalidated",
                resource_type="adult_contact_request", resource_id=request.pk,
                child_id=child_id, adult_id=target_id,
                metadata={"family_id": str(family_id), "relationship_id": str(rel.pk)},
            )
        record_audit_event(
            operation_id=operation_id, actor_id=actor_id,
            event_type="family.parallel_contact_suspended",
            resource_type="adult_contact_suspension", resource_id=episode.pk,
            child_id=child_id, adult_id=target_id,
            metadata={"family_id": str(family_id), "relationship_id": str(rel.pk)},
        )


def revoke_guardian_extraordinarily(
    *, operation_id, family_id, child_id, actor_id, target_relationship_id,
):
    """(revocation_id, replayed) — transacción única; API pública prohibida.

    Reintento idéntico sólo devuelve el resultado si el actor conserva tutela
    actual del mismo menor. Nueva intervención requiere UUID nuevo.
    """
    operation_id = _uuid(operation_id, "operation_id")
    family_id = _uuid(family_id, "family_id")
    child_id = _uuid(child_id, "child_id")
    actor_id = _uuid(actor_id, "actor_id")
    target_relationship_id = _uuid(target_relationship_id, "target_relationship_id")

    with family_authorization_transaction():
        _require_child_context(family_id, child_id)
        existing = FamilyExtraordinaryRevocation.objects.filter(pk=operation_id).first()
        if existing is not None:
            if (existing.family_id, existing.child_id, existing.actor_id,
                existing.revoked_relationship_id) != (
                family_id, child_id, actor_id, target_relationship_id,
            ):
                raise ExtraordinaryRevocationConflict("UUID reutilizado con otros parámetros.")
            if actor_id not in {g.guardian_id for g in _eligible(family_id, child_id)}:
                raise ExtraordinaryRevocationDenied("No hay tutela vigente para recuperar el resultado.")
            return existing.pk, True

        locked_family = Family.objects.select_for_update().get(pk=family_id)
        if locked_family.status != FamilyStatus.ACTIVE:
            raise ExtraordinaryRevocationDenied("Familia inactiva.")
        guardians = _eligible(family_id, child_id)
        guardians_by_id = {g.pk: g for g in guardians}
        actor_guardianships = [g for g in guardians if g.guardian_id == actor_id]
        target = guardians_by_id.get(target_relationship_id)
        if len(actor_guardianships) != 1 or target is None or target.guardian_id == actor_id:
            raise ExtraordinaryRevocationDenied("Solo otro tutor vigente del menor puede ser revocado.")
        if len([g for g in guardians if g.role == GuardianRole.PRIMARY]) != 1:
            raise ExtraordinaryRevocationConflict("Tutela PRIMARY actual inconsistente.")
        now = timezone.now()
        target.status = RelationshipStatus.REVOKED
        target.revoked_by_id = actor_id
        target.revoked_at = now
        target.save(update_fields=["status", "revoked_by", "revoked_at", "updated_at"])

        remaining = [g for g in guardians if g.pk != target.pk]
        successor = None
        if target.role == GuardianRole.PRIMARY:
            secondaries = [g for g in remaining if g.role == GuardianRole.SECONDARY]
            if not secondaries:
                raise ExtraordinaryRevocationConflict("Sin tutor elegible para sucesión PRIMARY.")
            successor = secondaries[0]  # orden created_at, id ascendente
            successor.role = GuardianRole.PRIMARY
            successor.save(update_fields=["role", "updated_at"])

        # Cuenta adulta revocada deja de ser miembro sólo si no tutela otro menor.
        if not GuardianRelationship.objects.filter(
            family_id=family_id, guardian_id=target.guardian_id,
            status=RelationshipStatus.ACTIVE,
        ).exists():
            FamilyMembership.objects.filter(
                family_id=family_id, user_id=target.guardian_id,
                status=MembershipStatus.ACTIVE,
            ).update(status=MembershipStatus.REMOVED)

        _suspend_parallel_contact(
            family_id=family_id, child_id=child_id,
            target_id=target.guardian_id, actor_id=actor_id,
            operation_id=operation_id, now=now,
        )
        remaining = _eligible(family_id, child_id)
        grace = _refresh_grace_locked(child_id, family_id, remaining, now)
        if len(remaining) == 1 and grace is None:
            grace = GuardianReplacementGrace(
                family_id=family_id, child_id=child_id,
                revoked_relationship=target, started_at=now,
                expires_at=now + timedelta(days=7),
                status=GuardianGraceStatus.ACTIVE,
            )
            grace.full_clean()
            grace.save()
        # Si existió una gracia previa, nunca se reabre ni amplía.
        event = FamilyExtraordinaryRevocation.objects.create(
            id=operation_id, family_id=family_id, child_id=child_id,
            actor_id=actor_id, revoked_relationship=target,
            promoted_relationship=successor, grace=grace if len(remaining) == 1 else None,
        )
        record_audit_event(
            operation_id=operation_id, actor_id=actor_id,
            event_type="family.guardian_extraordinarily_revoked",
            resource_type="family_extraordinary_revocation", resource_id=event.pk,
            child_id=child_id, adult_id=target.guardian_id,
            metadata={
                "family_id": str(family_id),
                "target_relationship_id": str(target.pk),
                "promoted_relationship_id": str(successor.pk) if successor else None,
                "grace_id": str(grace.pk) if grace and len(remaining) == 1 else None,
                "remaining_guardians": len(remaining),
            },
        )
        return event.pk, False


def child_has_ordinary_communication_eligibility(*, family_id, child_id, now=None):
    """Selector sin efectos; Messaging debe llamarlo DENTRO de la compuerta.

    No concede permiso de mensajería por sí solo: evalúa únicamente elegibilidad
    de cantidad/tutela. La autorización específica del canal se verifica aparte.
    """
    instant = now if now is not None else timezone.now()
    if not connection.in_atomic_block:
        raise RuntimeError("Evaluar dentro de la transacción de autorización.")
    _require_child_context(family_id, child_id)
    guardians = _eligible(family_id, child_id)
    if len(guardians) >= 2 and sum(g.role == GuardianRole.PRIMARY for g in guardians) == 1:
        return True
    if len(guardians) != 1 or guardians[0].role != GuardianRole.PRIMARY:
        return False
    grace = GuardianReplacementGrace.objects.filter(child_id=child_id, family_id=family_id).first()
    return bool(
        grace and grace.status == GuardianGraceStatus.ACTIVE
        and grace.started_at <= instant < grace.expires_at
    )
