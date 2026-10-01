from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from modules.moderation.enums import (
    ModerationCategory,
    PolicyScope,
    ProtectionLevel,
)
from modules.risk.enums import (
    RiskCorrelationFamily,
    RiskOutcome,
    RiskPerspectiveRole,
)


@dataclass(frozen=True)
class RiskPerspective:
    source_signal_id: UUID
    source_decision_id: UUID
    subject_child_id: UUID
    message_sender_id: UUID
    counterparty_id: UUID
    perspective_role: RiskPerspectiveRole
    correlation_family: RiskCorrelationFamily
    policy_scope: PolicyScope
    category: ModerationCategory
    rule_code: str
    protection_level: ProtectionLevel
    occurred_at: datetime


@dataclass(frozen=True)
class RiskEvaluation:
    outcome: RiskOutcome
    assessment_rule_code: str
    window_start: datetime
    window_end: datetime
    selected_evidence: tuple[RiskPerspective, ...]
