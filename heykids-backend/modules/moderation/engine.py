from collections.abc import Iterable

from modules.moderation.dto import (
    ModerationDetection,
    ModerationEvaluation,
)
from modules.moderation.enums import (
    DeliveryDecision,
    ModerationCategory,
    PolicyScope,
    ProtectionLevel,
)
from modules.moderation.exceptions import (
    ModerationValidationError,
)


POLICY_VERSION = "m5-v1"

MAX_POLICY_VERSION_LENGTH = 64
MAX_RULE_CODE_LENGTH = 96


_DELIVERY_PRECEDENCE = {
    DeliveryDecision.ALLOW: 0,
    DeliveryDecision.ALLOW_WITH_FLAG: 1,
    DeliveryDecision.BLOCK: 2,
}

_PROTECTION_PRECEDENCE = {
    ProtectionLevel.NONE: 0,
    ProtectionLevel.ORDINARY_SIGNAL: 1,
    ProtectionLevel.PRIORITY_SIGNAL: 2,
}


def _policy_scope(value) -> PolicyScope:
    try:
        return PolicyScope(value)
    except (TypeError, ValueError) as exc:
        raise ModerationValidationError(
            "policy_scope no es válido."
        ) from exc


def _category(value) -> ModerationCategory:
    try:
        return ModerationCategory(value)
    except (TypeError, ValueError) as exc:
        raise ModerationValidationError(
            "La categoría de Moderation no es válida."
        ) from exc


def _delivery_effect(value) -> DeliveryDecision:
    try:
        decision = DeliveryDecision(value)
    except (TypeError, ValueError) as exc:
        raise ModerationValidationError(
            "delivery_effect no es válido."
        ) from exc

    if decision == DeliveryDecision.ALLOW:
        raise ModerationValidationError(
            "Una detección no puede declarar ALLOW."
        )

    return decision


def _protection_level(value) -> ProtectionLevel:
    try:
        protection = ProtectionLevel(value)
    except (TypeError, ValueError) as exc:
        raise ModerationValidationError(
            "protection_level no es válido."
        ) from exc

    if protection == ProtectionLevel.NONE:
        raise ModerationValidationError(
            "Una detección debe producir una señal."
        )

    return protection


def _policy_version(value: str) -> str:
    if not isinstance(value, str):
        raise ModerationValidationError(
            "policy_version debe ser str."
        )

    normalized = value.strip()

    if not normalized:
        raise ModerationValidationError(
            "policy_version no puede estar vacío."
        )

    if len(normalized) > MAX_POLICY_VERSION_LENGTH:
        raise ModerationValidationError(
            "policy_version excede la longitud máxima."
        )

    return normalized


def _rule_code(value: str) -> str:
    if not isinstance(value, str):
        raise ModerationValidationError(
            "rule_code debe ser str."
        )

    normalized = value.strip()

    if not normalized:
        raise ModerationValidationError(
            "rule_code no puede estar vacío."
        )

    if len(normalized) > MAX_RULE_CODE_LENGTH:
        raise ModerationValidationError(
            "rule_code excede la longitud máxima."
        )

    return normalized


def _normalize_detection(
    detection,
) -> ModerationDetection:
    if not isinstance(detection, ModerationDetection):
        raise ModerationValidationError(
            "detections debe contener "
            "ModerationDetection."
        )

    return ModerationDetection(
        category=_category(detection.category),
        rule_code=_rule_code(detection.rule_code),
        delivery_effect=_delivery_effect(
            detection.delivery_effect
        ),
        protection_level=_protection_level(
            detection.protection_level
        ),
    )


def combine_detections(
    *,
    policy_scope,
    detections: Iterable[ModerationDetection],
    policy_version: str = POLICY_VERSION,
) -> ModerationEvaluation:
    """
    Combina todas las detecciones de un mensaje.

    El engine no inspecciona plaintext ni ejecuta reglas.
    Recibe detecciones estructuradas y resuelve sus dos ejes:

    delivery:
        BLOCK > ALLOW_WITH_FLAG > ALLOW

    protection:
        PRIORITY_SIGNAL > ORDINARY_SIGNAL > NONE

    Una detección individual nunca representa ALLOW/NONE:
    esos valores describen la ausencia de señales.
    """

    scope = _policy_scope(policy_scope)
    version = _policy_version(policy_version)

    try:
        candidates = tuple(detections)
    except TypeError as exc:
        raise ModerationValidationError(
            "detections debe ser iterable."
        ) from exc

    normalized = []
    seen_rule_codes = set()

    for candidate in candidates:
        detection = _normalize_detection(candidate)

        if detection.rule_code in seen_rule_codes:
            raise ModerationValidationError(
                "Una evaluación no puede contener "
                "rule_code duplicado."
            )

        seen_rule_codes.add(detection.rule_code)
        normalized.append(detection)

    detections_tuple = tuple(normalized)

    if not detections_tuple:
        return ModerationEvaluation(
            policy_scope=scope,
            policy_version=version,
            delivery_decision=DeliveryDecision.ALLOW,
            protection_level=ProtectionLevel.NONE,
            detections=(),
        )

    delivery_decision = max(
        (
            detection.delivery_effect
            for detection in detections_tuple
        ),
        key=_DELIVERY_PRECEDENCE.__getitem__,
    )

    protection_level = max(
        (
            detection.protection_level
            for detection in detections_tuple
        ),
        key=_PROTECTION_PRECEDENCE.__getitem__,
    )

    return ModerationEvaluation(
        policy_scope=scope,
        policy_version=version,
        delivery_decision=delivery_decision,
        protection_level=protection_level,
        detections=detections_tuple,
    )
