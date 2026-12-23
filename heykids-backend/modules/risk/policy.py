from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta
from uuid import UUID

from modules.risk.dto import (
    RiskEvaluation,
    RiskPerspective,
)
from modules.risk.enums import (
    RiskCorrelationFamily,
    RiskOutcome,
    RiskPerspectiveRole,
)
from modules.risk.exceptions import (
    RiskPolicyCompatibilityError,
    RiskValidationError,
)


SHORT_WINDOW = timedelta(hours=24)
SUSTAINED_WINDOW = timedelta(days=7)

DIRECT_KILL_SINGLE_EVENT = "DIRECT_KILL_SINGLE_EVENT_V1"
SEXUAL_IMAGE_REQUEST_SINGLE_EVENT = (
    "SEXUAL_IMAGE_REQUEST_SINGLE_EVENT_V1"
)
DIRECT_PHYSICAL_REPEAT_24H = "DIRECT_PHYSICAL_REPEAT_24H_V1"
DIRECT_PHYSICAL_REPEAT_7D = "DIRECT_PHYSICAL_REPEAT_7D_V1"
PERSONAL_INFORMATION_REPEAT_24H = (
    "PERSONAL_INFORMATION_REPEAT_24H_V1"
)
PERSONAL_INFORMATION_REPEAT_7D = (
    "PERSONAL_INFORMATION_REPEAT_7D_V1"
)
M5_PRIORITY_DIRECT_PATH = "M5_PRIORITY_DIRECT_PATH_V1"
NO_ESCALATION = "NO_ESCALATION_V1"
VERBAL_AGGRESSION_LEXICON = "VERBAL_AGGRESSION_LEXICON_V1"
VERBAL_AGGRESSION_SINGLE_EVENT = "VERBAL_AGGRESSION_SINGLE_EVENT_V1"

THREAT_DIRECT_KILL = "THREAT_DIRECT_KILL_V1"
THREAT_DIRECT_PHYSICAL = "THREAT_DIRECT_PHYSICAL_V1"
SEXUAL_IMAGE_REQUEST = "SEXUAL_IMAGE_REQUEST_V1"

PERSONAL_INFORMATION_RULES = frozenset(
    {
        "PERSONAL_EMAIL_EXPLICIT_V1",
        "PERSONAL_PHONE_EXPLICIT_V1",
        "PERSONAL_ADDRESS_EXPLICIT_V1",
    }
)

PERSONAL_REQUEST = "PERSONAL_REQUEST_EXPLICIT_V1"

SELF_REPORTED_CHILD_VULNERABILITY_RULES = frozenset(
    {
        "VULNERABILITY_THREAT_RECEIVED_V1",
        "VULNERABILITY_SELF_HARM_V1",
    }
)

SELF_REPORTED_SEXUAL_RULES = frozenset(
    {
        "SEXUAL_REQUEST_RECEIVED_V1",
    }
)


@dataclass(frozen=True)
class _DecisionEvent:
    decision_id: UUID
    occurred_at: datetime


@dataclass(frozen=True)
class _Window:
    decision_ids: tuple[UUID, ...]
    window_start: datetime
    window_end: datetime

    @property
    def count(self):
        return len(self.decision_ids)

    @property
    def span(self):
        return self.window_end - self.window_start


def _validation_error(message):
    raise RiskValidationError(message)


def _compatibility_error(message):
    raise RiskPolicyCompatibilityError(message)


def _evidence_sort_key(perspective):
    return (
        perspective.occurred_at,
        perspective.source_decision_id.int,
        perspective.source_signal_id.int,
    )


def _ordered_evidence(perspectives):
    return tuple(
        sorted(
            perspectives,
            key=_evidence_sort_key,
        )
    )


def _validate_input(
    *,
    trigger_decision_id,
    perspectives,
):
    if not isinstance(trigger_decision_id, UUID):
        _validation_error(
            "trigger_decision_id debe ser UUID."
        )

    try:
        candidates = tuple(perspectives)
    except TypeError as exc:
        raise RiskValidationError(
            "perspectives debe ser iterable."
        ) from exc

    if not candidates:
        _validation_error(
            "perspectives no puede estar vacío."
        )

    for perspective in candidates:
        if not isinstance(perspective, RiskPerspective):
            _validation_error(
                "perspectives debe contener RiskPerspective."
            )

        if not isinstance(
            perspective.source_signal_id,
            UUID,
        ):
            _validation_error(
                "source_signal_id debe ser UUID."
            )

        if not isinstance(
            perspective.source_decision_id,
            UUID,
        ):
            _validation_error(
                "source_decision_id debe ser UUID."
            )

    signal_ids = [
        perspective.source_signal_id
        for perspective in candidates
    ]

    if len(signal_ids) != len(set(signal_ids)):
        _validation_error(
            "perspectives no puede contener source_signal_id duplicado."
        )

    trigger_evidence = tuple(
        perspective
        for perspective in candidates
        if perspective.source_decision_id == trigger_decision_id
    )

    if not trigger_evidence:
        _validation_error(
            "perspectives debe contener evidencia de trigger_decision_id."
        )

    group = (
        candidates[0].subject_child_id,
        candidates[0].counterparty_id,
        candidates[0].perspective_role,
        candidates[0].correlation_family,
    )

    for perspective in candidates[1:]:
        candidate_group = (
            perspective.subject_child_id,
            perspective.counterparty_id,
            perspective.perspective_role,
            perspective.correlation_family,
        )

        if candidate_group != group:
            _validation_error(
                "Todas las perspectivas deben pertenecer "
                "al mismo grupo de correlación."
            )

    event_time_by_decision = {}

    for perspective in candidates:
        previous = event_time_by_decision.setdefault(
            perspective.source_decision_id,
            perspective.occurred_at,
        )

        if previous != perspective.occurred_at:
            _validation_error(
                "Una ModerationDecision no puede tener múltiples "
                "event-times dentro de la misma evaluación."
            )

    return (
        _ordered_evidence(candidates),
        _ordered_evidence(trigger_evidence),
    )


def _validate_policy_group(perspectives):
    first = perspectives[0]

    try:
        role = RiskPerspectiveRole(
            first.perspective_role
        )
    except (TypeError, ValueError) as exc:
        raise RiskPolicyCompatibilityError(
            "perspective_role no es compatible con risk-policy-v1."
        ) from exc

    try:
        family = RiskCorrelationFamily(
            first.correlation_family
        )
    except (TypeError, ValueError) as exc:
        raise RiskPolicyCompatibilityError(
            "correlation_family no es compatible con risk-policy-v1."
        ) from exc

    rules = {
        perspective.rule_code
        for perspective in perspectives
    }

    if role == RiskPerspectiveRole.SELF_REPORTED:
        if family == RiskCorrelationFamily.CHILD_VULNERABILITY:
            allowed = SELF_REPORTED_CHILD_VULNERABILITY_RULES
        elif family == RiskCorrelationFamily.SEXUAL_REQUEST:
            allowed = SELF_REPORTED_SEXUAL_RULES
        else:
            _compatibility_error(
                "SELF_REPORTED no es compatible con esta "
                "correlation_family en risk-policy-v1."
            )

        if not rules.issubset(allowed):
            _compatibility_error(
                "El grupo SELF_REPORTED contiene rule_code "
                "incompatible con risk-policy-v1."
            )

        return role, family

    if role in {
        RiskPerspectiveRole.ACTOR,
        RiskPerspectiveRole.TARGET,
    }:
        if family == RiskCorrelationFamily.DIRECT_THREAT:
            allowed = {
                THREAT_DIRECT_KILL,
                THREAT_DIRECT_PHYSICAL,
            }
        elif family == RiskCorrelationFamily.VERBAL_AGGRESSION:
            allowed = {VERBAL_AGGRESSION_LEXICON}
        elif family == RiskCorrelationFamily.SEXUAL_REQUEST:
            allowed = {
                SEXUAL_IMAGE_REQUEST,
            }
        elif (
            family == RiskCorrelationFamily.PERSONAL_INFORMATION
            and role == RiskPerspectiveRole.TARGET
        ):
            allowed = {
                PERSONAL_REQUEST,
            }
        else:
            _compatibility_error(
                "La combinación role + correlation_family "
                "no es compatible con risk-policy-v1."
            )

        if not rules.issubset(allowed):
            _compatibility_error(
                "El grupo contiene rule_code incompatible "
                "con risk-policy-v1."
            )

        return role, family

    if role == RiskPerspectiveRole.INVOLVED:
        if family != RiskCorrelationFamily.PERSONAL_INFORMATION:
            _compatibility_error(
                "INVOLVED sólo es compatible con "
                "PERSONAL_INFORMATION en risk-policy-v1."
            )

        if not rules.issubset(PERSONAL_INFORMATION_RULES):
            _compatibility_error(
                "El grupo INVOLVED contiene rule_code "
                "incompatible con risk-policy-v1."
            )

        return role, family

    _compatibility_error(
        "perspective_role no soportado por risk-policy-v1."
    )


def _decision_events(perspectives):
    event_times = {}

    for perspective in perspectives:
        event_times.setdefault(
            perspective.source_decision_id,
            perspective.occurred_at,
        )

    return tuple(
        _DecisionEvent(
            decision_id=decision_id,
            occurred_at=occurred_at,
        )
        for decision_id, occurred_at in sorted(
            event_times.items(),
            key=lambda item: (
                item[1],
                item[0].int,
            ),
        )
    )


def _window_is_better(candidate, current):
    if current is None:
        return True

    if candidate.count != current.count:
        return candidate.count > current.count

    if candidate.span != current.span:
        return candidate.span < current.span

    if candidate.window_end != current.window_end:
        return candidate.window_end > current.window_end

    candidate_ids = tuple(
        decision_id.int
        for decision_id in candidate.decision_ids
    )
    current_ids = tuple(
        decision_id.int
        for decision_id in current.decision_ids
    )

    return candidate_ids < current_ids


def _best_window(
    *,
    trigger_decision_id,
    perspectives,
    maximum_span,
):
    events = _decision_events(perspectives)

    trigger_indexes = [
        index
        for index, event in enumerate(events)
        if event.decision_id == trigger_decision_id
    ]

    if not trigger_indexes:
        _validation_error(
            "La evidencia elegible debe contener trigger_decision_id."
        )

    trigger_index = trigger_indexes[0]
    best = None

    for start in range(0, trigger_index + 1):
        for end in range(trigger_index, len(events)):
            window_start = events[start].occurred_at
            window_end = events[end].occurred_at

            if window_end - window_start > maximum_span:
                continue

            candidate = _Window(
                decision_ids=tuple(
                    event.decision_id
                    for event in events[start:end + 1]
                ),
                window_start=window_start,
                window_end=window_end,
            )

            if _window_is_better(candidate, best):
                best = candidate

    if best is None:
        _validation_error(
            "No fue posible construir una ventana válida "
            "que contenga trigger_decision_id."
        )

    return best


def _evidence_for_window(
    *,
    perspectives,
    window,
):
    decision_ids = set(window.decision_ids)

    return _ordered_evidence(
        perspective
        for perspective in perspectives
        if perspective.source_decision_id in decision_ids
    )


def _evaluation(
    *,
    outcome,
    assessment_rule_code,
    selected_evidence,
):
    evidence = _ordered_evidence(selected_evidence)

    if not evidence:
        _validation_error(
            "RiskEvaluation requiere evidencia seleccionada."
        )

    window_start = min(
        perspective.occurred_at
        for perspective in evidence
    )
    window_end = max(
        perspective.occurred_at
        for perspective in evidence
    )

    return RiskEvaluation(
        outcome=outcome,
        assessment_rule_code=assessment_rule_code,
        window_start=window_start,
        window_end=window_end,
        selected_evidence=evidence,
    )


def _single_event_evaluation(
    *,
    trigger_evidence,
):
    trigger_rules = {
        perspective.rule_code
        for perspective in trigger_evidence
    }

    if THREAT_DIRECT_KILL in trigger_rules:
        return _evaluation(
            outcome=RiskOutcome.ESCALATED,
            assessment_rule_code=DIRECT_KILL_SINGLE_EVENT,
            selected_evidence=trigger_evidence,
        )

    if VERBAL_AGGRESSION_LEXICON in trigger_rules:
        return _evaluation(
            outcome=RiskOutcome.ESCALATED,
            assessment_rule_code=VERBAL_AGGRESSION_SINGLE_EVENT,
            selected_evidence=trigger_evidence,
        )

    if SEXUAL_IMAGE_REQUEST in trigger_rules:
        return _evaluation(
            outcome=RiskOutcome.ESCALATED,
            assessment_rule_code=(
                SEXUAL_IMAGE_REQUEST_SINGLE_EVENT
            ),
            selected_evidence=trigger_evidence,
        )

    return None


def _priority_direct_path(
    *,
    trigger_evidence,
    role,
):
    if role != RiskPerspectiveRole.SELF_REPORTED:
        return None

    return _evaluation(
        outcome=RiskOutcome.NO_ESCALATION,
        assessment_rule_code=M5_PRIORITY_DIRECT_PATH,
        selected_evidence=trigger_evidence,
    )


def _physical_evidence(perspectives):
    return tuple(
        perspective
        for perspective in perspectives
        if perspective.rule_code == THREAT_DIRECT_PHYSICAL
    )


def _personal_information_evidence(
    *,
    perspectives,
    role,
):
    if role == RiskPerspectiveRole.INVOLVED:
        allowed = PERSONAL_INFORMATION_RULES
    elif role == RiskPerspectiveRole.TARGET:
        allowed = {
            PERSONAL_REQUEST,
        }
    else:
        return ()

    return tuple(
        perspective
        for perspective in perspectives
        if perspective.rule_code in allowed
    )


def _recurrence_evaluation(
    *,
    trigger_decision_id,
    eligible_evidence,
    short_threshold,
    sustained_threshold,
    short_rule_code,
    sustained_rule_code,
):
    trigger_eligible = any(
        perspective.source_decision_id == trigger_decision_id
        for perspective in eligible_evidence
    )

    if not trigger_eligible:
        return None

    short_window = _best_window(
        trigger_decision_id=trigger_decision_id,
        perspectives=eligible_evidence,
        maximum_span=SHORT_WINDOW,
    )

    if short_window.count >= short_threshold:
        return _evaluation(
            outcome=RiskOutcome.ESCALATED,
            assessment_rule_code=short_rule_code,
            selected_evidence=_evidence_for_window(
                perspectives=eligible_evidence,
                window=short_window,
            ),
        )

    sustained_window = _best_window(
        trigger_decision_id=trigger_decision_id,
        perspectives=eligible_evidence,
        maximum_span=SUSTAINED_WINDOW,
    )

    if sustained_window.count >= sustained_threshold:
        return _evaluation(
            outcome=RiskOutcome.ESCALATED,
            assessment_rule_code=sustained_rule_code,
            selected_evidence=_evidence_for_window(
                perspectives=eligible_evidence,
                window=sustained_window,
            ),
        )

    return _evaluation(
        outcome=RiskOutcome.NO_ESCALATION,
        assessment_rule_code=NO_ESCALATION,
        selected_evidence=_evidence_for_window(
            perspectives=eligible_evidence,
            window=sustained_window,
        ),
    )


def evaluate_risk_group(
    *,
    trigger_decision_id: UUID,
    perspectives: Iterable[RiskPerspective],
) -> RiskEvaluation:
    """
    Aplica risk-policy-v1 de forma pura sobre un grupo normalizado.

    No consulta base de datos, no ejecuta reglas M5 y no persiste datos.
    """

    (
        candidates,
        trigger_evidence,
    ) = _validate_input(
        trigger_decision_id=trigger_decision_id,
        perspectives=perspectives,
    )

    role, family = _validate_policy_group(candidates)

    severity = _single_event_evaluation(
        trigger_evidence=trigger_evidence,
    )

    if severity is not None:
        return severity

    if (
        family == RiskCorrelationFamily.DIRECT_THREAT
        and role in {
            RiskPerspectiveRole.ACTOR,
            RiskPerspectiveRole.TARGET,
        }
    ):
        physical = _physical_evidence(candidates)

        recurrence = _recurrence_evaluation(
            trigger_decision_id=trigger_decision_id,
            eligible_evidence=physical,
            short_threshold=2,
            sustained_threshold=3,
            short_rule_code=DIRECT_PHYSICAL_REPEAT_24H,
            sustained_rule_code=DIRECT_PHYSICAL_REPEAT_7D,
        )

        if recurrence is not None:
            return recurrence

    if family == RiskCorrelationFamily.PERSONAL_INFORMATION:
        personal = _personal_information_evidence(
            perspectives=candidates,
            role=role,
        )

        recurrence = _recurrence_evaluation(
            trigger_decision_id=trigger_decision_id,
            eligible_evidence=personal,
            short_threshold=2,
            sustained_threshold=3,
            short_rule_code=PERSONAL_INFORMATION_REPEAT_24H,
            sustained_rule_code=PERSONAL_INFORMATION_REPEAT_7D,
        )

        if recurrence is not None:
            return recurrence

    priority = _priority_direct_path(
        trigger_evidence=trigger_evidence,
        role=role,
    )

    if priority is not None:
        return priority

    _compatibility_error(
        "El grupo no corresponde a una regla evaluable "
        "por risk-policy-v1."
    )
