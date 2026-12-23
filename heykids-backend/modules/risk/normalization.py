from dataclasses import dataclass
from uuid import UUID

from modules.accounts.models import UserType
from modules.messaging.models import ConversationType
from modules.moderation.enums import (
    DeliveryDecision,
    ModerationCategory,
    PolicyScope,
    ProtectionLevel,
)
from modules.moderation.models import ModerationSignal
from modules.risk.dto import RiskPerspective
from modules.risk.enums import (
    RiskCorrelationFamily,
    RiskPerspectiveRole,
)
from modules.risk.exceptions import (
    RiskPolicyCompatibilityError,
    RiskStateError,
    RiskValidationError,
)


_SELF_REPORTED = "SELF_REPORTED"
_DIRECT = "DIRECT"
_PERSONAL_INFORMATION = "PERSONAL_INFORMATION"
_PERSONAL_REQUEST = "PERSONAL_REQUEST"


_CHILD_SENDER_SCOPES = frozenset(
    {
        PolicyScope.CHILD_TO_CHILD,
        PolicyScope.CHILD_TO_GUARDIAN,
        PolicyScope.CHILD_TO_AUTHORIZED_ADULT,
    }
)

_ALL_SCOPES = frozenset(PolicyScope.values)

_PERSONAL_INFORMATION_SCOPES = frozenset(
    {
        PolicyScope.CHILD_TO_CHILD,
        PolicyScope.CHILD_TO_AUTHORIZED_ADULT,
        PolicyScope.AUTHORIZED_ADULT_TO_CHILD,
    }
)


@dataclass(frozen=True)
class _RuleSpec:
    family: RiskCorrelationFamily
    category: ModerationCategory
    delivery_effect: DeliveryDecision
    protection_level: ProtectionLevel
    allowed_scopes: frozenset
    normalization_kind: str


_RULE_SPECS = {
    "VERBAL_AGGRESSION_LEXICON_V1": _RuleSpec(
        family=RiskCorrelationFamily.VERBAL_AGGRESSION,
        category=ModerationCategory.VERBAL_AGGRESSION,
        delivery_effect=DeliveryDecision.ALLOW_WITH_FLAG,
        protection_level=ProtectionLevel.ORDINARY_SIGNAL,
        allowed_scopes=frozenset({PolicyScope.CHILD_TO_CHILD}),
        normalization_kind=_DIRECT,
    ),
    "VULNERABILITY_THREAT_RECEIVED_V1": _RuleSpec(
        family=RiskCorrelationFamily.CHILD_VULNERABILITY,
        category=ModerationCategory.CHILD_VULNERABILITY,
        delivery_effect=DeliveryDecision.ALLOW_WITH_FLAG,
        protection_level=ProtectionLevel.PRIORITY_SIGNAL,
        allowed_scopes=_CHILD_SENDER_SCOPES,
        normalization_kind=_SELF_REPORTED,
    ),
    "SEXUAL_REQUEST_RECEIVED_V1": _RuleSpec(
        family=RiskCorrelationFamily.SEXUAL_REQUEST,
        category=ModerationCategory.SEXUAL_CONTENT,
        delivery_effect=DeliveryDecision.ALLOW_WITH_FLAG,
        protection_level=ProtectionLevel.PRIORITY_SIGNAL,
        allowed_scopes=_CHILD_SENDER_SCOPES,
        normalization_kind=_SELF_REPORTED,
    ),
    "VULNERABILITY_SELF_HARM_V1": _RuleSpec(
        family=RiskCorrelationFamily.CHILD_VULNERABILITY,
        category=ModerationCategory.CHILD_VULNERABILITY,
        delivery_effect=DeliveryDecision.ALLOW_WITH_FLAG,
        protection_level=ProtectionLevel.PRIORITY_SIGNAL,
        allowed_scopes=_CHILD_SENDER_SCOPES,
        normalization_kind=_SELF_REPORTED,
    ),
    "THREAT_DIRECT_KILL_V1": _RuleSpec(
        family=RiskCorrelationFamily.DIRECT_THREAT,
        category=ModerationCategory.THREATS_AND_INTIMIDATION,
        delivery_effect=DeliveryDecision.BLOCK,
        protection_level=ProtectionLevel.ORDINARY_SIGNAL,
        allowed_scopes=_ALL_SCOPES,
        normalization_kind=_DIRECT,
    ),
    "THREAT_DIRECT_PHYSICAL_V1": _RuleSpec(
        family=RiskCorrelationFamily.DIRECT_THREAT,
        category=ModerationCategory.THREATS_AND_INTIMIDATION,
        delivery_effect=DeliveryDecision.BLOCK,
        protection_level=ProtectionLevel.ORDINARY_SIGNAL,
        allowed_scopes=_ALL_SCOPES,
        normalization_kind=_DIRECT,
    ),
    "SEXUAL_IMAGE_REQUEST_V1": _RuleSpec(
        family=RiskCorrelationFamily.SEXUAL_REQUEST,
        category=ModerationCategory.SEXUAL_CONTENT,
        delivery_effect=DeliveryDecision.BLOCK,
        protection_level=ProtectionLevel.ORDINARY_SIGNAL,
        allowed_scopes=_ALL_SCOPES,
        normalization_kind=_DIRECT,
    ),
    "PERSONAL_EMAIL_EXPLICIT_V1": _RuleSpec(
        family=RiskCorrelationFamily.PERSONAL_INFORMATION,
        category=ModerationCategory.PERSONAL_INFORMATION,
        delivery_effect=DeliveryDecision.BLOCK,
        protection_level=ProtectionLevel.ORDINARY_SIGNAL,
        allowed_scopes=_PERSONAL_INFORMATION_SCOPES,
        normalization_kind=_PERSONAL_INFORMATION,
    ),
    "PERSONAL_PHONE_EXPLICIT_V1": _RuleSpec(
        family=RiskCorrelationFamily.PERSONAL_INFORMATION,
        category=ModerationCategory.PERSONAL_INFORMATION,
        delivery_effect=DeliveryDecision.BLOCK,
        protection_level=ProtectionLevel.ORDINARY_SIGNAL,
        allowed_scopes=_PERSONAL_INFORMATION_SCOPES,
        normalization_kind=_PERSONAL_INFORMATION,
    ),
    "PERSONAL_ADDRESS_EXPLICIT_V1": _RuleSpec(
        family=RiskCorrelationFamily.PERSONAL_INFORMATION,
        category=ModerationCategory.PERSONAL_INFORMATION,
        delivery_effect=DeliveryDecision.BLOCK,
        protection_level=ProtectionLevel.ORDINARY_SIGNAL,
        allowed_scopes=_PERSONAL_INFORMATION_SCOPES,
        normalization_kind=_PERSONAL_INFORMATION,
    ),
    "PERSONAL_REQUEST_EXPLICIT_V1": _RuleSpec(
        family=RiskCorrelationFamily.PERSONAL_INFORMATION,
        category=ModerationCategory.PERSONAL_INFORMATION,
        delivery_effect=DeliveryDecision.BLOCK,
        protection_level=ProtectionLevel.ORDINARY_SIGNAL,
        allowed_scopes=frozenset(
            {
                PolicyScope.AUTHORIZED_ADULT_TO_CHILD,
            }
        ),
        normalization_kind=_PERSONAL_REQUEST,
    ),
}

SUPPORTED_RULE_CODES = frozenset(_RULE_SPECS)


@dataclass(frozen=True)
class _ResolvedParticipants:
    message_sender_id: UUID
    child_ids: tuple[UUID, ...]
    adult_id: UUID | None
    other_participant_id: UUID


def _compatibility_error(message):
    raise RiskPolicyCompatibilityError(message)


def _canonical_enum(value, enum_class, field_name):
    try:
        return enum_class(value)
    except (TypeError, ValueError) as exc:
        raise RiskPolicyCompatibilityError(
            f"{field_name} no es compatible con risk-normalization-v1."
        ) from exc


def _rule_spec(signal, scope):
    rule_code = signal.rule_code

    if not isinstance(rule_code, str) or not rule_code.strip():
        _compatibility_error(
            "rule_code no es compatible con risk-normalization-v1."
        )

    spec = _RULE_SPECS.get(rule_code)

    if spec is None:
        _compatibility_error(
            f"rule_code desconocido para risk-normalization-v1: "
            f"{rule_code!r}."
        )

    if scope not in spec.allowed_scopes:
        _compatibility_error(
            "La combinación policy_scope + rule_code no es "
            "compatible con risk-normalization-v1."
        )

    category = _canonical_enum(
        signal.category,
        ModerationCategory,
        "category",
    )
    delivery_effect = _canonical_enum(
        signal.delivery_effect,
        DeliveryDecision,
        "delivery_effect",
    )
    protection_level = _canonical_enum(
        signal.protection_level,
        ProtectionLevel,
        "protection_level",
    )

    if category != spec.category:
        _compatibility_error(
            "category no coincide con el contrato del rule_code."
        )

    if delivery_effect != spec.delivery_effect:
        _compatibility_error(
            "delivery_effect no coincide con el contrato del rule_code."
        )

    if protection_level != spec.protection_level:
        _compatibility_error(
            "protection_level no coincide con el contrato del rule_code."
        )

    return spec


def _resolve_participants(decision, scope):
    conversation = decision.conversation
    sender = decision.sender

    if scope == PolicyScope.CHILD_TO_CHILD:
        if (
            conversation.conversation_type
            != ConversationType.CHILD_CHILD
            or conversation.pair_id is None
        ):
            raise RiskStateError(
                "CHILD_TO_CHILD requiere una Conversation CHILD_CHILD."
            )

        pair = conversation.pair

        if (
            pair.child_a.user_type != UserType.CHILD
            or pair.child_b.user_type != UserType.CHILD
        ):
            raise RiskStateError(
                "ContactPair debe contener únicamente cuentas CHILD."
            )

        child_ids = (
            pair.child_a_id,
            pair.child_b_id,
        )

        if sender.id not in child_ids:
            raise RiskStateError(
                "El sender no pertenece al ContactPair de la Conversation."
            )

        other_id = (
            pair.child_b_id
            if sender.id == pair.child_a_id
            else pair.child_a_id
        )

        return _ResolvedParticipants(
            message_sender_id=sender.id,
            child_ids=child_ids,
            adult_id=None,
            other_participant_id=other_id,
        )

    child_to_adult = scope in {
        PolicyScope.CHILD_TO_GUARDIAN,
        PolicyScope.CHILD_TO_AUTHORIZED_ADULT,
    }
    adult_to_child = scope in {
        PolicyScope.GUARDIAN_TO_CHILD,
        PolicyScope.AUTHORIZED_ADULT_TO_CHILD,
    }

    if not child_to_adult and not adult_to_child:
        raise RiskPolicyCompatibilityError(
            "policy_scope no es compatible con risk-normalization-v1."
        )

    if (
        conversation.conversation_type
        != ConversationType.CHILD_ADULT
        or conversation.child_id is None
        or conversation.adult_id is None
    ):
        raise RiskStateError(
            "El policy_scope requiere una Conversation CHILD_ADULT."
        )

    if conversation.child.user_type != UserType.CHILD:
        raise RiskStateError(
            "Conversation.child debe corresponder a una cuenta CHILD."
        )

    if conversation.adult.user_type != UserType.ADULT:
        raise RiskStateError(
            "Conversation.adult debe corresponder a una cuenta ADULT."
        )

    if child_to_adult:
        if sender.id != conversation.child_id:
            raise RiskStateError(
                "El sender debe coincidir con Conversation.child."
            )

        other_id = conversation.adult_id

    else:
        if sender.id != conversation.adult_id:
            raise RiskStateError(
                "El sender debe coincidir con Conversation.adult."
            )

        other_id = conversation.child_id

    return _ResolvedParticipants(
        message_sender_id=sender.id,
        child_ids=(conversation.child_id,),
        adult_id=conversation.adult_id,
        other_participant_id=other_id,
    )


def _perspective(
    *,
    signal,
    subject_child_id,
    message_sender_id,
    counterparty_id,
    perspective_role,
    family,
    scope,
):
    return RiskPerspective(
        source_signal_id=signal.id,
        source_decision_id=signal.decision_id,
        subject_child_id=subject_child_id,
        message_sender_id=message_sender_id,
        counterparty_id=counterparty_id,
        perspective_role=perspective_role,
        correlation_family=family,
        policy_scope=scope,
        category=ModerationCategory(signal.category),
        rule_code=signal.rule_code,
        protection_level=ProtectionLevel(
            signal.protection_level
        ),
        occurred_at=signal.decision.created_at,
    )


def _normalize_self_reported(
    *,
    signal,
    scope,
    spec,
    participants,
):
    subject_child_id = participants.message_sender_id

    if subject_child_id not in participants.child_ids:
        raise RiskStateError(
            "SELF_REPORTED requiere un sender CHILD."
        )

    return (
        _perspective(
            signal=signal,
            subject_child_id=subject_child_id,
            message_sender_id=participants.message_sender_id,
            counterparty_id=participants.other_participant_id,
            perspective_role=RiskPerspectiveRole.SELF_REPORTED,
            family=spec.family,
            scope=scope,
        ),
    )


def _normalize_direct(
    *,
    signal,
    scope,
    spec,
    participants,
):
    if scope == PolicyScope.CHILD_TO_CHILD:
        sender_id = participants.message_sender_id
        target_id = participants.other_participant_id

        perspectives = (
            _perspective(
                signal=signal,
                subject_child_id=sender_id,
                message_sender_id=sender_id,
                counterparty_id=target_id,
                perspective_role=RiskPerspectiveRole.ACTOR,
                family=spec.family,
                scope=scope,
            ),
            _perspective(
                signal=signal,
                subject_child_id=target_id,
                message_sender_id=sender_id,
                counterparty_id=sender_id,
                perspective_role=RiskPerspectiveRole.TARGET,
                family=spec.family,
                scope=scope,
            ),
        )

        return perspectives

    child_id = participants.child_ids[0]
    adult_id = participants.adult_id

    if scope in {
        PolicyScope.CHILD_TO_GUARDIAN,
        PolicyScope.CHILD_TO_AUTHORIZED_ADULT,
    }:
        return (
            _perspective(
                signal=signal,
                subject_child_id=child_id,
                message_sender_id=participants.message_sender_id,
                counterparty_id=adult_id,
                perspective_role=RiskPerspectiveRole.ACTOR,
                family=spec.family,
                scope=scope,
            ),
        )

    return (
        _perspective(
            signal=signal,
            subject_child_id=child_id,
            message_sender_id=participants.message_sender_id,
            counterparty_id=adult_id,
            perspective_role=RiskPerspectiveRole.TARGET,
            family=spec.family,
            scope=scope,
        ),
    )


def _normalize_personal_information(
    *,
    signal,
    scope,
    spec,
    participants,
):
    if scope == PolicyScope.CHILD_TO_CHILD:
        child_a_id, child_b_id = participants.child_ids

        return (
            _perspective(
                signal=signal,
                subject_child_id=child_a_id,
                message_sender_id=participants.message_sender_id,
                counterparty_id=child_b_id,
                perspective_role=RiskPerspectiveRole.INVOLVED,
                family=spec.family,
                scope=scope,
            ),
            _perspective(
                signal=signal,
                subject_child_id=child_b_id,
                message_sender_id=participants.message_sender_id,
                counterparty_id=child_a_id,
                perspective_role=RiskPerspectiveRole.INVOLVED,
                family=spec.family,
                scope=scope,
            ),
        )

    child_id = participants.child_ids[0]

    return (
        _perspective(
            signal=signal,
            subject_child_id=child_id,
            message_sender_id=participants.message_sender_id,
            counterparty_id=participants.adult_id,
            perspective_role=RiskPerspectiveRole.INVOLVED,
            family=spec.family,
            scope=scope,
        ),
    )


def _normalize_personal_request(
    *,
    signal,
    scope,
    spec,
    participants,
):
    child_id = participants.child_ids[0]

    return (
        _perspective(
            signal=signal,
            subject_child_id=child_id,
            message_sender_id=participants.message_sender_id,
            counterparty_id=participants.adult_id,
            perspective_role=RiskPerspectiveRole.TARGET,
            family=spec.family,
            scope=scope,
        ),
    )


def _sort_key(perspective):
    return (
        perspective.subject_child_id.int,
        str(perspective.perspective_role),
        perspective.counterparty_id.int,
        perspective.source_signal_id.int,
    )


def normalize_moderation_signal(signal):
    """
    Convierte una ModerationSignal durable en perspectivas Risk v1.

    No inspecciona Message, plaintext ni reglas lingüísticas de M5.
    """

    if not isinstance(signal, ModerationSignal):
        raise RiskValidationError(
            "signal debe ser una ModerationSignal."
        )

    if (
        signal._state.adding
        or signal._state.db is None
    ):
        raise RiskValidationError(
            "ModerationSignal debe estar persistida."
        )

    decision = signal.decision

    scope = _canonical_enum(
        decision.policy_scope,
        PolicyScope,
        "policy_scope",
    )

    spec = _rule_spec(signal, scope)
    participants = _resolve_participants(decision, scope)

    if spec.normalization_kind == _SELF_REPORTED:
        perspectives = _normalize_self_reported(
            signal=signal,
            scope=scope,
            spec=spec,
            participants=participants,
        )

    elif spec.normalization_kind == _DIRECT:
        perspectives = _normalize_direct(
            signal=signal,
            scope=scope,
            spec=spec,
            participants=participants,
        )

    elif spec.normalization_kind == _PERSONAL_INFORMATION:
        perspectives = _normalize_personal_information(
            signal=signal,
            scope=scope,
            spec=spec,
            participants=participants,
        )

    elif spec.normalization_kind == _PERSONAL_REQUEST:
        perspectives = _normalize_personal_request(
            signal=signal,
            scope=scope,
            spec=spec,
            participants=participants,
        )

    else:
        raise RiskPolicyCompatibilityError(
            "Tipo interno de normalización no soportado."
        )

    return tuple(
        sorted(
            perspectives,
            key=_sort_key,
        )
    )
