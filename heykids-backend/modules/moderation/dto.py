from dataclasses import dataclass

from modules.moderation.enums import (
    DeliveryDecision,
    ModerationCategory,
    PolicyScope,
    ProtectionLevel,
)


@dataclass(frozen=True)
class ModerationDetection:
    category: ModerationCategory
    rule_code: str
    delivery_effect: DeliveryDecision
    protection_level: ProtectionLevel


@dataclass(frozen=True)
class ModerationEvaluation:
    policy_scope: PolicyScope
    policy_version: str
    delivery_decision: DeliveryDecision
    protection_level: ProtectionLevel
    detections: tuple[ModerationDetection, ...]


@dataclass(frozen=True)
class BodyFingerprint:
    digest: bytes
    key_version: str
