from dataclasses import dataclass
from datetime import timedelta
from uuid import UUID

from django.core.exceptions import ValidationError
from django.db.models import Q

from modules.messaging.models import ConversationType
from modules.moderation.enums import (
    ModerationCategory,
    PolicyScope,
    ProtectionLevel,
)
from modules.moderation.models import (
    ModerationDecision,
    ModerationSignal,
)
from modules.risk import (
    RISK_NORMALIZATION_VERSION,
    RISK_POLICY_VERSION,
)
from modules.risk.dto import RiskPerspective
from modules.risk.enums import (
    RiskCorrelationFamily,
    RiskPerspectiveRole,
)
from modules.risk.exceptions import (
    RiskIdempotencyConflictError,
    RiskPolicyCompatibilityError,
    RiskStateError,
    RiskValidationError,
)
from modules.risk.locking import risk_transaction
from modules.risk.models import (
    RiskAssessment,
    RiskAssessmentEvidence,
    RiskEvidence,
)
from modules.risk.normalization import (
    SUPPORTED_RULE_CODES,
    normalize_moderation_signal,
)
from modules.risk.policy import (
    VERBAL_AGGRESSION_LEXICON,
    PERSONAL_INFORMATION_RULES,
    PERSONAL_REQUEST,
    SELF_REPORTED_CHILD_VULNERABILITY_RULES,
    SELF_REPORTED_SEXUAL_RULES,
    SEXUAL_IMAGE_REQUEST,
    SUSTAINED_WINDOW,
    THREAT_DIRECT_KILL,
    THREAT_DIRECT_PHYSICAL,
    evaluate_risk_group,
)


@dataclass(frozen=True)
class RiskProcessingResult:
    decision: ModerationDecision
    assessments: tuple[RiskAssessment, ...]
    created: bool


def _canonical_decision_id(value) -> UUID:
    if isinstance(value, UUID):
        return value

    if not isinstance(value, str):
        raise RiskValidationError(
            "decision_id debe ser UUID o str."
        )

    normalized = value.strip()

    if not normalized:
        raise RiskValidationError(
            "decision_id no puede estar vacío."
        )

    try:
        return UUID(normalized)
    except ValueError as exc:
        raise RiskValidationError(
            "decision_id no es un UUID válido."
        ) from exc


def _decision_queryset():
    return (
        ModerationDecision.objects
        .select_related(
            "sender",
            "conversation",
            "conversation__child",
            "conversation__adult",
            "conversation__pair",
            "conversation__pair__child_a",
            "conversation__pair__child_b",
        )
        .prefetch_related("signals")
    )


def _load_decision(decision_id):
    try:
        return _decision_queryset().get(pk=decision_id)
    except ModerationDecision.DoesNotExist as exc:
        raise RiskStateError(
            "ModerationDecision no existe."
        ) from exc


def _ordered_perspectives(perspectives):
    return tuple(
        sorted(
            perspectives,
            key=lambda perspective: (
                perspective.occurred_at,
                perspective.source_decision_id.int,
                perspective.source_signal_id.int,
                perspective.subject_child_id.int,
                perspective.counterparty_id.int,
                str(perspective.perspective_role),
                str(perspective.correlation_family),
            ),
        )
    )


def _normalize_decision(decision):
    perspectives = []

    for signal in decision.signals.all():
        perspectives.extend(
            normalize_moderation_signal(signal)
        )

    return _ordered_perspectives(perspectives)


def _group_key(perspective):
    return (
        perspective.subject_child_id,
        perspective.counterparty_id,
        RiskPerspectiveRole(
            perspective.perspective_role
        ).value,
        RiskCorrelationFamily(
            perspective.correlation_family
        ).value,
    )


def _assessment_group_key(assessment):
    return (
        assessment.subject_child_id,
        assessment.counterparty_id,
        assessment.perspective_role,
        assessment.correlation_family,
    )


def _group_sort_key(group):
    return (
        group[0].int,
        group[1].int,
        group[2],
        group[3],
    )


def _assessment_sort_key(assessment):
    return _group_sort_key(
        _assessment_group_key(assessment)
    )


def _group_trigger_perspectives(perspectives):
    grouped = {}

    for perspective in perspectives:
        grouped.setdefault(
            _group_key(perspective),
            [],
        ).append(perspective)

    return {
        group: _ordered_perspectives(items)
        for group, items in grouped.items()
    }


def _subject_child_ids(groups):
    return tuple(
        sorted(
            {
                group[0]
                for group in groups
            },
            key=lambda value: value.int,
        )
    )


def _evidence_identity_from_perspective(
    perspective,
):
    return (
        perspective.source_signal_id,
        perspective.subject_child_id,
        RiskPerspectiveRole(
            perspective.perspective_role
        ).value,
        RISK_NORMALIZATION_VERSION,
    )


def _evidence_identity(evidence):
    return (
        evidence.source_signal_id,
        evidence.subject_child_id,
        evidence.perspective_role,
        evidence.normalization_version,
    )


def _evidence_sort_key(evidence):
    return (
        evidence.occurred_at,
        evidence.source_signal.decision_id.int,
        evidence.source_signal_id.int,
        evidence.subject_child_id.int,
        evidence.counterparty_id.int,
        evidence.perspective_role,
        evidence.correlation_family,
    )


def _validate_model(instance, error_message):
    try:
        instance.full_clean()
    except ValidationError as exc:
        raise RiskStateError(
            error_message
        ) from exc


def _assert_evidence_matches_perspective(
    evidence,
    perspective,
):
    expected = {
        "source_signal_id": perspective.source_signal_id,
        "subject_child_id": perspective.subject_child_id,
        "counterparty_id": perspective.counterparty_id,
        "perspective_role": RiskPerspectiveRole(
            perspective.perspective_role
        ).value,
        "correlation_family": RiskCorrelationFamily(
            perspective.correlation_family
        ).value,
        "policy_scope": str(
            perspective.policy_scope
        ),
        "category": str(
            perspective.category
        ),
        "rule_code": perspective.rule_code,
        "protection_level": str(
            perspective.protection_level
        ),
        "normalization_version": (
            RISK_NORMALIZATION_VERSION
        ),
        "occurred_at": perspective.occurred_at,
    }

    actual = {
        "source_signal_id": evidence.source_signal_id,
        "subject_child_id": evidence.subject_child_id,
        "counterparty_id": evidence.counterparty_id,
        "perspective_role": evidence.perspective_role,
        "correlation_family": evidence.correlation_family,
        "policy_scope": evidence.policy_scope,
        "category": evidence.category,
        "rule_code": evidence.rule_code,
        "protection_level": evidence.protection_level,
        "normalization_version": (
            evidence.normalization_version
        ),
        "occurred_at": evidence.occurred_at,
    }

    if actual != expected:
        raise RiskIdempotencyConflictError(
            "RiskEvidence existente no coincide con la "
            "normalización determinística esperada."
        )


def _perspective_from_evidence(evidence):
    _validate_model(
        evidence,
        "RiskEvidence persistida es incompatible.",
    )

    decision = evidence.source_signal.decision

    return RiskPerspective(
        source_signal_id=evidence.source_signal_id,
        source_decision_id=decision.id,
        subject_child_id=evidence.subject_child_id,
        message_sender_id=decision.sender_id,
        counterparty_id=evidence.counterparty_id,
        perspective_role=RiskPerspectiveRole(
            evidence.perspective_role
        ),
        correlation_family=RiskCorrelationFamily(
            evidence.correlation_family
        ),
        policy_scope=PolicyScope(
            evidence.policy_scope
        ),
        category=ModerationCategory(
            evidence.category
        ),
        rule_code=evidence.rule_code,
        protection_level=ProtectionLevel(
            evidence.protection_level
        ),
        occurred_at=evidence.occurred_at,
    )


def _rules_for_group(group):
    role = RiskPerspectiveRole(group[2])
    family = RiskCorrelationFamily(group[3])

    if role == RiskPerspectiveRole.SELF_REPORTED:
        if (
            family
            == RiskCorrelationFamily.CHILD_VULNERABILITY
        ):
            return (
                SELF_REPORTED_CHILD_VULNERABILITY_RULES
            )

        if (
            family
            == RiskCorrelationFamily.SEXUAL_REQUEST
        ):
            return SELF_REPORTED_SEXUAL_RULES

    if role in {
        RiskPerspectiveRole.ACTOR,
        RiskPerspectiveRole.TARGET,
    }:
        if family == RiskCorrelationFamily.VERBAL_AGGRESSION:
            return frozenset({VERBAL_AGGRESSION_LEXICON})

        if family == RiskCorrelationFamily.DIRECT_THREAT:
            return frozenset(
                {
                    THREAT_DIRECT_KILL,
                    THREAT_DIRECT_PHYSICAL,
                }
            )

        if (
            family
            == RiskCorrelationFamily.SEXUAL_REQUEST
        ):
            return frozenset(
                {
                    SEXUAL_IMAGE_REQUEST,
                }
            )

        if (
            role == RiskPerspectiveRole.TARGET
            and family
            == RiskCorrelationFamily.PERSONAL_INFORMATION
        ):
            return frozenset(
                {
                    PERSONAL_REQUEST,
                }
            )

    if (
        role == RiskPerspectiveRole.INVOLVED
        and family
        == RiskCorrelationFamily.PERSONAL_INFORMATION
    ):
        return PERSONAL_INFORMATION_RULES

    raise RiskPolicyCompatibilityError(
        "Grupo no compatible con risk-policy-v1."
    )


def _participant_filter(
    *,
    subject_child_id,
    counterparty_id,
):
    child_adult = Q(
        decision__conversation__conversation_type=(
            ConversationType.CHILD_ADULT
        ),
        decision__conversation__child_id=(
            subject_child_id
        ),
        decision__conversation__adult_id=(
            counterparty_id
        ),
    )

    child_child = (
        Q(
            decision__conversation__conversation_type=(
                ConversationType.CHILD_CHILD
            ),
        )
        & (
            Q(
                decision__conversation__pair__child_a_id=(
                    subject_child_id
                ),
                decision__conversation__pair__child_b_id=(
                    counterparty_id
                ),
            )
            | Q(
                decision__conversation__pair__child_a_id=(
                    counterparty_id
                ),
                decision__conversation__pair__child_b_id=(
                    subject_child_id
                ),
            )
        )
    )

    return child_adult | child_child


def _candidate_signals(
    *,
    trigger_decision,
    group,
):
    subject_child_id = group[0]
    counterparty_id = group[1]
    rule_codes = _rules_for_group(group)

    lower_bound = (
        trigger_decision.created_at
        - SUSTAINED_WINDOW
    )
    upper_bound = (
        trigger_decision.created_at
        + SUSTAINED_WINDOW
    )

    return (
        ModerationSignal.objects
        .select_related(
            "decision",
            "decision__sender",
            "decision__conversation",
            "decision__conversation__child",
            "decision__conversation__adult",
            "decision__conversation__pair",
            "decision__conversation__pair__child_a",
            "decision__conversation__pair__child_b",
        )
        .filter(
            decision__created_at__gte=lower_bound,
            decision__created_at__lte=upper_bound,
            rule_code__in=rule_codes,
        )
        .filter(
            _participant_filter(
                subject_child_id=subject_child_id,
                counterparty_id=counterparty_id,
            )
        )
        .order_by(
            "decision__created_at",
            "decision_id",
            "id",
        )
    )


def _candidate_perspectives(
    *,
    trigger_decision,
    group,
):
    perspectives = []

    for signal in _candidate_signals(
        trigger_decision=trigger_decision,
        group=group,
    ):
        for perspective in normalize_moderation_signal(
            signal
        ):
            if _group_key(perspective) == group:
                perspectives.append(perspective)

    result = _ordered_perspectives(perspectives)

    if not any(
        perspective.source_decision_id
        == trigger_decision.id
        for perspective in result
    ):
        raise RiskStateError(
            "La evidencia candidata del grupo no contiene "
            "la trigger_decision."
        )

    return result


def _existing_active_assessments(decision_id):
    return tuple(
        RiskAssessment.objects
        .select_for_update(of=("self",))
        .select_related(
            "trigger_decision",
            "trigger_decision__conversation",
            "subject_child",
            "counterparty",
        )
        .filter(
            trigger_decision_id=decision_id,
            normalization_version=(
                RISK_NORMALIZATION_VERSION
            ),
            policy_version=RISK_POLICY_VERSION,
        )
        .order_by(
            "subject_child_id",
            "counterparty_id",
            "perspective_role",
            "correlation_family",
            "id",
        )
    )


def _trigger_evidence_queryset(decision_id):
    return (
        RiskEvidence.objects
        .select_for_update(of=("self",))
        .select_related(
            "source_signal",
            "source_signal__decision",
            "source_signal__decision__sender",
            "source_signal__decision__conversation",
            "subject_child",
            "counterparty",
        )
        .filter(
            source_signal__decision_id=decision_id,
            normalization_version=(
                RISK_NORMALIZATION_VERSION
            ),
        )
    )


def _assert_no_unexpected_trigger_evidence(
    *,
    decision_id,
    trigger_perspectives,
):
    expected = {
        _evidence_identity_from_perspective(
            perspective
        )
        for perspective in trigger_perspectives
    }

    existing = tuple(
        _trigger_evidence_queryset(decision_id)
    )

    for evidence in existing:
        if _evidence_identity(evidence) not in expected:
            raise RiskIdempotencyConflictError(
                "Existe RiskEvidence inesperada para la "
                "trigger_decision bajo la versión activa."
            )


def _validate_complete_replay(
    *,
    decision,
    trigger_groups,
    trigger_perspectives,
    assessments,
):
    expected_groups = set(trigger_groups)
    actual_groups = {
        _assessment_group_key(assessment)
        for assessment in assessments
    }

    if actual_groups != expected_groups:
        raise RiskStateError(
            "El trigger posee un conjunto parcial o inesperado "
            "de RiskAssessment."
        )

    expected_by_identity = {
        _evidence_identity_from_perspective(
            perspective
        ): perspective
        for perspective in trigger_perspectives
    }

    trigger_evidence = tuple(
        _trigger_evidence_queryset(decision.id)
    )

    actual_trigger_identities = {
        _evidence_identity(evidence)
        for evidence in trigger_evidence
    }

    if (
        actual_trigger_identities
        != set(expected_by_identity)
    ):
        raise RiskStateError(
            "La persistencia Risk del trigger no contiene "
            "todas sus perspectivas normalizadas esperadas."
        )

    for evidence in trigger_evidence:
        perspective = expected_by_identity[
            _evidence_identity(evidence)
        ]

        _assert_evidence_matches_perspective(
            evidence,
            perspective,
        )

    assessments_by_group = {
        _assessment_group_key(assessment): assessment
        for assessment in assessments
    }

    for group in sorted(
        trigger_groups,
        key=_group_sort_key,
    ):
        assessment = assessments_by_group[group]

        _validate_model(
            assessment,
            "RiskAssessment persistida es incompatible.",
        )

        links = tuple(
            assessment.evidence_links
            .select_related(
                "evidence",
                "evidence__source_signal",
                "evidence__source_signal__decision",
                "evidence__source_signal__decision__sender",
                "evidence__source_signal__decision__conversation",
                "evidence__subject_child",
                "evidence__counterparty",
            )
            .order_by(
                "evidence__occurred_at",
                "evidence__source_signal__decision_id",
                "evidence__source_signal_id",
                "id",
            )
        )

        if not links:
            raise RiskStateError(
                "RiskAssessment persistida no posee evidencia."
            )

        for link in links:
            _validate_model(
                link,
                "RiskAssessmentEvidence persistida "
                "es incompatible.",
            )

            if (
                _group_key(
                    _perspective_from_evidence(
                        link.evidence
                    )
                )
                != group
            ):
                raise RiskStateError(
                    "RiskAssessmentEvidence pertenece a "
                    "otro grupo de correlación."
                )

            if (
                link.evidence.normalization_version
                != RISK_NORMALIZATION_VERSION
            ):
                raise RiskStateError(
                    "RiskAssessmentEvidence utiliza otra "
                    "normalization_version."
                )

        linked_perspectives = tuple(
            _perspective_from_evidence(
                link.evidence
            )
            for link in links
        )

        expected_trigger_for_group = {
            _evidence_identity_from_perspective(
                perspective
            )
            for perspective in trigger_groups[group]
        }

        actual_trigger_for_group = {
            _evidence_identity(link.evidence)
            for link in links
            if (
                link.evidence.source_signal.decision_id
                == decision.id
            )
        }

        if (
            actual_trigger_for_group
            != expected_trigger_for_group
        ):
            raise RiskStateError(
                "Las relaciones del assessment no contienen "
                "la evidencia completa de su trigger."
            )

        replay_evaluation = evaluate_risk_group(
            trigger_decision_id=decision.id,
            perspectives=linked_perspectives,
        )

        replay_evidence_ids = tuple(
            perspective.source_signal_id
            for perspective
            in replay_evaluation.selected_evidence
        )

        linked_evidence_ids = tuple(
            perspective.source_signal_id
            for perspective
            in _ordered_perspectives(
                linked_perspectives
            )
        )

        if replay_evidence_ids != linked_evidence_ids:
            raise RiskStateError(
                "Las relaciones de evidencia del assessment "
                "son incompletas o contienen evidencia extra."
            )

        if (
            assessment.outcome
            != str(replay_evaluation.outcome)
            or assessment.assessment_rule_code
            != replay_evaluation.assessment_rule_code
            or assessment.window_start
            != replay_evaluation.window_start
            or assessment.window_end
            != replay_evaluation.window_end
        ):
            raise RiskIdempotencyConflictError(
                "RiskAssessment existente no coincide con "
                "su snapshot determinístico."
            )

    return tuple(
        sorted(
            assessments,
            key=_assessment_sort_key,
        )
    )


def _materialize_evidence(perspective):
    existing = (
        RiskEvidence.objects
        .select_for_update(of=("self",))
        .select_related(
            "source_signal",
            "source_signal__decision",
            "source_signal__decision__sender",
            "source_signal__decision__conversation",
            "subject_child",
            "counterparty",
        )
        .filter(
            source_signal_id=(
                perspective.source_signal_id
            ),
            subject_child_id=(
                perspective.subject_child_id
            ),
            perspective_role=RiskPerspectiveRole(
                perspective.perspective_role
            ).value,
            normalization_version=(
                RISK_NORMALIZATION_VERSION
            ),
        )
        .first()
    )

    if existing is not None:
        _assert_evidence_matches_perspective(
            existing,
            perspective,
        )
        _validate_model(
            existing,
            "RiskEvidence existente es incompatible.",
        )
        return existing

    evidence = RiskEvidence(
        source_signal_id=perspective.source_signal_id,
        subject_child_id=perspective.subject_child_id,
        counterparty_id=perspective.counterparty_id,
        perspective_role=RiskPerspectiveRole(
            perspective.perspective_role
        ).value,
        correlation_family=RiskCorrelationFamily(
            perspective.correlation_family
        ).value,
        policy_scope=str(
            perspective.policy_scope
        ),
        category=str(
            perspective.category
        ),
        rule_code=perspective.rule_code,
        protection_level=str(
            perspective.protection_level
        ),
        normalization_version=(
            RISK_NORMALIZATION_VERSION
        ),
        occurred_at=perspective.occurred_at,
    )

    _validate_model(
        evidence,
        "RiskEvidence nueva es incompatible.",
    )
    evidence.save()

    return evidence


def _create_assessment(
    *,
    decision,
    group,
    evaluation,
):
    evidences = tuple(
        _materialize_evidence(perspective)
        for perspective
        in evaluation.selected_evidence
    )

    assessment = RiskAssessment(
        trigger_decision=decision,
        subject_child_id=group[0],
        counterparty_id=group[1],
        perspective_role=group[2],
        correlation_family=group[3],
        normalization_version=(
            RISK_NORMALIZATION_VERSION
        ),
        policy_version=RISK_POLICY_VERSION,
        outcome=str(evaluation.outcome),
        assessment_rule_code=(
            evaluation.assessment_rule_code
        ),
        window_start=evaluation.window_start,
        window_end=evaluation.window_end,
    )

    _validate_model(
        assessment,
        "RiskAssessment nueva es incompatible.",
    )
    assessment.save()

    for evidence in sorted(
        evidences,
        key=_evidence_sort_key,
    ):
        link = RiskAssessmentEvidence(
            assessment=assessment,
            evidence=evidence,
        )

        _validate_model(
            link,
            "RiskAssessmentEvidence nueva es incompatible.",
        )
        link.save()

    return assessment


def process_moderation_decision(
    decision_id,
) -> RiskProcessingResult:
    normalized_decision_id = _canonical_decision_id(
        decision_id
    )

    initial_decision = _load_decision(
        normalized_decision_id
    )

    initial_signals = tuple(
        initial_decision.signals.all()
    )

    if not initial_signals:
        return RiskProcessingResult(
            decision=initial_decision,
            assessments=(),
            created=False,
        )

    initial_perspectives = _normalize_decision(
        initial_decision
    )

    if not initial_perspectives:
        raise RiskStateError(
            "Una decisión con señales debe producir "
            "perspectivas Risk."
        )

    initial_groups = _group_trigger_perspectives(
        initial_perspectives
    )

    locked_subject_ids = _subject_child_ids(
        initial_groups
    )

    with risk_transaction(locked_subject_ids):
        decision = _load_decision(
            normalized_decision_id
        )

        signals = tuple(
            decision.signals.all()
        )

        if not signals:
            raise RiskStateError(
                "La ModerationDecision perdió sus señales "
                "durante el procesamiento Risk."
            )

        trigger_perspectives = _normalize_decision(
            decision
        )

        trigger_groups = _group_trigger_perspectives(
            trigger_perspectives
        )

        authoritative_subject_ids = (
            _subject_child_ids(trigger_groups)
        )

        if (
            authoritative_subject_ids
            != locked_subject_ids
        ):
            raise RiskStateError(
                "El conjunto de subject_child cambió antes "
                "del chequeo autoritativo."
            )

        existing_assessments = (
            _existing_active_assessments(
                decision.id
            )
        )

        if existing_assessments:
            assessments = _validate_complete_replay(
                decision=decision,
                trigger_groups=trigger_groups,
                trigger_perspectives=(
                    trigger_perspectives
                ),
                assessments=existing_assessments,
            )

            return RiskProcessingResult(
                decision=decision,
                assessments=assessments,
                created=False,
            )

        _assert_no_unexpected_trigger_evidence(
            decision_id=decision.id,
            trigger_perspectives=(
                trigger_perspectives
            ),
        )

        created_assessments = []

        for group in sorted(
            trigger_groups,
            key=_group_sort_key,
        ):
            candidates = _candidate_perspectives(
                trigger_decision=decision,
                group=group,
            )

            evaluation = evaluate_risk_group(
                trigger_decision_id=decision.id,
                perspectives=candidates,
            )

            assessment = _create_assessment(
                decision=decision,
                group=group,
                evaluation=evaluation,
            )

            created_assessments.append(
                assessment
            )

        assessments = tuple(
            sorted(
                created_assessments,
                key=_assessment_sort_key,
            )
        )

        return RiskProcessingResult(
            decision=decision,
            assessments=assessments,
            created=True,
        )
