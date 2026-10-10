"""Captura histórica M7: solo evidencia de tutelas, jamás grants de lectura.

Llamar exclusivamente para ModerationDecision NUEVAS, desde Messaging,
antes del COMMIT y con authorization_transaction() ya adquirido.
Un replay posterior NO puede reconstruir tutores desde el estado presente.
"""

from uuid import UUID

from django.db import connection, transaction
from django.utils import timezone

from modules.accounts.models import User, UserType
from modules.alerts.models import (
    AlertAudienceAtEvent,
    AlertAudienceCapture,
)
from modules.families.models import (
    FamilyMembership,
    FamilyStatus,
    GuardianRelationship,
    MembershipStatus,
    RelationshipStatus,
)
from modules.messaging.models import ConversationType
from modules.moderation.models import ModerationDecision, ModerationSignal


class AudienceCaptureStateError(Exception):
    """Fuente inválida, transacción ausente o snapshot histórico inconsistente."""


def _subjects_for_conversation(conversation) -> tuple[UUID, ...]:
    if conversation.conversation_type == ConversationType.CHILD_CHILD:
        if conversation.pair_id is None:
            raise AudienceCaptureStateError("CHILD_CHILD sin ContactPair.")
        subject_ids = (conversation.pair.child_a_id, conversation.pair.child_b_id)
    elif conversation.conversation_type == ConversationType.CHILD_ADULT:
        subject_ids = (conversation.child_id,)
    else:
        raise AudienceCaptureStateError("Tipo de conversación desconocido.")

    if any(subject_id is None for subject_id in subject_ids):
        raise AudienceCaptureStateError("Conversation sin identidad CHILD completa.")
    normalized = tuple(sorted(set(subject_ids), key=str))
    if len(normalized) != len(subject_ids):
        raise AudienceCaptureStateError("Los sujetos deben ser CHILD distintos.")
    child_count = User.objects.filter(
        pk__in=normalized,
        user_type=UserType.CHILD,
    ).count()
    if child_count != len(normalized):
        raise AudienceCaptureStateError("Participantes CHILD inválidos.")
    return normalized


def _active_family_for_child(child_id):
    family_ids = list(
        FamilyMembership.objects.filter(
            user_id=child_id,
            user__user_type=UserType.CHILD,
            user__is_active=True,
            status=MembershipStatus.ACTIVE,
            family__status=FamilyStatus.ACTIVE,
        ).values_list("family_id", flat=True).distinct()[:2]
    )
    # Ambigüedad o falta de familia: snapshot completo pero sin candidatos.
    return family_ids[0] if len(family_ids) == 1 else None


def _current_guardians(child_id, family_id):
    if family_id is None:
        return []
    return list(
        GuardianRelationship.objects.filter(
            child_id=child_id,
            family_id=family_id,
            status=RelationshipStatus.ACTIVE,
            guardian__user_type=UserType.ADULT,
            guardian__is_active=True,
            guardian__family_memberships__family_id=family_id,
            guardian__family_memberships__status=MembershipStatus.ACTIVE,
        ).distinct().order_by("pk")
    )


def capture_audience_for_new_decision(*, decision_id) -> tuple[UUID, ...]:
    """Persiste snapshots completos de TODOS los CHILD de la conversación.

    Precondición de seguridad: invocar únicamente desde el camino `created=True`
    de M5, dentro de la transacción exterior de autorización de Messaging.
    No es un proceso de recuperación: si falta un snapshot histórico, nunca
    volver a llamarlo después del commit para consultar tutelas actuales.

    Retorna IDs de capturas nuevas o históricas ya completas; sin señales M5
    no se necesita captura. Cualquier error revierte todos los snapshots
    generados aquí gracias al savepoint.
    """
    if connection.vendor != "postgresql" or not connection.in_atomic_block:
        raise AudienceCaptureStateError("Captura requiere transacción PostgreSQL.")

    with transaction.atomic():
        decision = (
            ModerationDecision.objects.select_related("conversation__pair")
            .get(pk=decision_id)
        )
        if not ModerationSignal.objects.filter(decision_id=decision.pk).exists():
            return ()

        subject_ids = _subjects_for_conversation(decision.conversation)
        existing = list(
            AlertAudienceCapture.objects.filter(
                moderation_decision_id=decision.pk,
            ).values_list("subject_child_id", "id", "completed_at")
        )
        if existing:
            # No completar ni aceptar capturas históricas incompletas.
            if (
                {subject_id for subject_id, _, _ in existing} != set(subject_ids)
                or any(completed_at is None for _, _, completed_at in existing)
            ):
                raise AudienceCaptureStateError("Snapshot histórico incompleto.")
            return tuple(capture_id for _, capture_id, _ in existing)

        capture_ids = []
        for subject_id in subject_ids:
            family_id = _active_family_for_child(subject_id)
            candidates = _current_guardians(subject_id, family_id)
            if len({guardian.guardian_id for guardian in candidates}) != len(candidates):
                raise AudienceCaptureStateError("Tutelas candidatas ambiguas.")
            capture = AlertAudienceCapture.objects.create(
                moderation_decision_id=decision.pk,
                subject_child_id=subject_id,
                family_id=family_id,
            )
            AlertAudienceAtEvent.objects.bulk_create([
                AlertAudienceAtEvent(
                    capture=capture,
                    guardian_id=guardian.guardian_id,
                    guardian_relationship_id=guardian.pk,
                )
                for guardian in candidates
            ])
            # La constancia temporal se emite solo después de escribir candidatos.
            capture.completed_at = timezone.now()
            capture.save(update_fields=["completed_at"])
            capture_ids.append(capture.pk)

        return tuple(capture_ids)
