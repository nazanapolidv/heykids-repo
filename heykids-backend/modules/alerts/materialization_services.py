"""M7.4-3A: materialización durable de alertas, sin permisos ni entregas.

M5 PRIORITY_SIGNAL y M6 ESCALATED son fuentes independientes. Este servicio
puede ejecutarse reiteradamente sobre una decisión ya confirmada; no ejecuta
Risk ni consulta o reconstruye las tutelas actuales.
"""

from dataclasses import dataclass
from uuid import UUID

from django.db import transaction

from modules.accounts.models import User, UserType
from modules.alerts.models import Alert, AlertEvidence
from modules.messaging.models import ConversationType
from modules.moderation.enums import ProtectionLevel
from modules.moderation.models import ModerationDecision
from modules.risk.enums import RiskOutcome
from modules.risk.normalization import normalize_moderation_signal


class AlertMaterializationStateError(Exception):
    """Inconsistencia de una fuente durable o de su atribución a un menor."""


@dataclass(frozen=True)
class AlertMaterializationResult:
    decision_id: UUID
    alert_ids: tuple[UUID, ...]
    created_alerts: int
    created_evidence: int


def _participant_counterparties(conversation) -> dict[UUID, UUID]:
    if conversation.conversation_type == ConversationType.CHILD_CHILD:
        if conversation.pair_id is None:
            raise AlertMaterializationStateError("Conversation CHILD_CHILD sin par.")
        ids = (conversation.pair.child_a_id, conversation.pair.child_b_id)
        counterparts = (ids[1], ids[0])
    elif conversation.conversation_type == ConversationType.CHILD_ADULT:
        ids = (conversation.child_id,)
        counterparts = (conversation.adult_id,)
    else:
        raise AlertMaterializationStateError("Tipo de conversación inválido.")

    if (
        any(child_id is None for child_id in ids)
        or any(counterparty_id is None for counterparty_id in counterparts)
        or len(set(ids)) != len(ids)
    ):
        raise AlertMaterializationStateError("Participantes inconsistentes.")
    if User.objects.filter(pk__in=ids, user_type=UserType.CHILD).count() != len(ids):
        raise AlertMaterializationStateError("Identidades CHILD inconsistentes.")
    if conversation.conversation_type == ConversationType.CHILD_ADULT and not User.objects.filter(
        pk=counterparts[0], user_type=UserType.ADULT
    ).exists():
        raise AlertMaterializationStateError("Contraparte ADULT inconsistente.")
    return dict(zip(ids, counterparts))


def _eligible_evidence(decision, counterpart_by_child):
    """Normaliza y VALIDA todas las fuentes antes de insertar una sola alerta."""
    by_child: dict[UUID, dict[str, set[UUID]]] = {}

    for signal in decision.signals.all():
        if signal.protection_level != ProtectionLevel.PRIORITY_SIGNAL:
            continue

        # Reutilizamos la atribución semántica de M6: no suponemos que el
        # subject_child sea siempre el remitente o ambos participantes.
        perspectives = tuple(normalize_moderation_signal(signal))
        if not perspectives:
            raise AlertMaterializationStateError("Señal prioritaria sin perspectiva.")

        for perspective in perspectives:
            child_id = perspective.subject_child_id
            if (
                perspective.source_signal_id != signal.pk
                or perspective.source_decision_id != decision.pk
                or child_id not in counterpart_by_child
                or perspective.counterparty_id != counterpart_by_child[child_id]
                or perspective.message_sender_id != decision.sender_id
            ):
                raise AlertMaterializationStateError("Perspectiva M5 inconsistente.")
            by_child.setdefault(child_id, {"m5": set(), "m6": set()})["m5"].add(signal.pk)

    for assessment in decision.risk_assessments.all():
        if assessment.outcome != RiskOutcome.ESCALATED:
            continue
        if (
            assessment.trigger_decision_id != decision.pk
            or assessment.subject_child_id not in counterpart_by_child
            or assessment.counterparty_id != counterpart_by_child[assessment.subject_child_id]
        ):
            raise AlertMaterializationStateError("Evaluación M6 inconsistente.")
        by_child.setdefault(
            assessment.subject_child_id, {"m5": set(), "m6": set()}
        )["m6"].add(assessment.pk)

    return by_child


def materialize_alerts_for_decision(*, decision_id) -> AlertMaterializationResult:
    """Crea como máximo una Alert por (decision, CHILD), uniendo evidencias.

    Requiere decisión M5 durable. No hace ninguna escritura de tutela ni de
    destinatarios, y no deriva permisos de la existencia de una Alert.
    Un M6 NO_ESCALATION no suprime una evidencia prioritaria M5.
    La fila de ModerationDecision serializa invocaciones concurrentes para el
    mismo evento, mientras las UNIQUE de Alert/AlertEvidence son defensa extra.
    """
    with transaction.atomic():
        decision = ModerationDecision.objects.select_for_update().get(pk=decision_id)
        counterpart_by_child = _participant_counterparties(decision.conversation)
        by_child = _eligible_evidence(decision, counterpart_by_child)

        alert_ids: list[UUID] = []
        created_alerts = 0
        created_evidence = 0

        for child_id in sorted(by_child, key=str):
            alert, created = Alert.objects.get_or_create(
                trigger_decision_id=decision.pk,
                subject_child_id=child_id,
            )
            created_alerts += int(created)
            alert_ids.append(alert.pk)
            for signal_id in sorted(by_child[child_id]["m5"], key=str):
                _, created = AlertEvidence.objects.get_or_create(
                    alert=alert, moderation_signal_id=signal_id,
                )
                created_evidence += int(created)
            for assessment_id in sorted(by_child[child_id]["m6"], key=str):
                _, created = AlertEvidence.objects.get_or_create(
                    alert=alert, risk_assessment_id=assessment_id,
                )
                created_evidence += int(created)

        return AlertMaterializationResult(
            decision_id=decision.pk,
            alert_ids=tuple(alert_ids),
            created_alerts=created_alerts,
            created_evidence=created_evidence,
        )
