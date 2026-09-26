from dataclasses import FrozenInstanceError

from django.test import SimpleTestCase

from modules.moderation.dto import (
    BodyFingerprint,
    ModerationDetection,
    ModerationEvaluation,
)
from modules.moderation.enums import (
    DeliveryDecision,
    ModerationCategory,
    PolicyScope,
    ProtectionLevel,
)


class ModerationDomainContractTests(SimpleTestCase):
    def test_expected_enum_values_are_stable(self):
        self.assertEqual(
            DeliveryDecision.BLOCK,
            "BLOCK",
        )
        self.assertEqual(
            ProtectionLevel.PRIORITY_SIGNAL,
            "PRIORITY_SIGNAL",
        )
        self.assertEqual(
            PolicyScope.CHILD_TO_GUARDIAN,
            "CHILD_TO_GUARDIAN",
        )
        self.assertEqual(
            ModerationCategory.CHILD_VULNERABILITY,
            "CHILD_VULNERABILITY",
        )

    def test_detection_is_immutable(self):
        detection = ModerationDetection(
            category=ModerationCategory.PERSONAL_INFORMATION,
            rule_code="PERSONAL_PHONE_EXPLICIT_V1",
            delivery_effect=DeliveryDecision.BLOCK,
            protection_level=ProtectionLevel.ORDINARY_SIGNAL,
        )

        with self.assertRaises(FrozenInstanceError):
            detection.rule_code = "OTHER"

    def test_evaluation_can_preserve_multiple_detections(self):
        detections = (
            ModerationDetection(
                category=ModerationCategory.PERSONAL_INFORMATION,
                rule_code="PERSONAL_ADDRESS_EXPLICIT_V1",
                delivery_effect=DeliveryDecision.BLOCK,
                protection_level=ProtectionLevel.ORDINARY_SIGNAL,
            ),
            ModerationDetection(
                category=ModerationCategory.CHILD_VULNERABILITY,
                rule_code="VULNERABILITY_HELP_REQUEST_V1",
                delivery_effect=DeliveryDecision.ALLOW_WITH_FLAG,
                protection_level=ProtectionLevel.PRIORITY_SIGNAL,
            ),
        )

        evaluation = ModerationEvaluation(
            policy_scope=PolicyScope.CHILD_TO_CHILD,
            policy_version="m5-v1",
            delivery_decision=DeliveryDecision.BLOCK,
            protection_level=ProtectionLevel.PRIORITY_SIGNAL,
            detections=detections,
        )

        self.assertEqual(len(evaluation.detections), 2)
        self.assertEqual(
            evaluation.delivery_decision,
            DeliveryDecision.BLOCK,
        )
        self.assertEqual(
            evaluation.protection_level,
            ProtectionLevel.PRIORITY_SIGNAL,
        )

    def test_body_fingerprint_is_immutable(self):
        fingerprint = BodyFingerprint(
            digest=b"x" * 32,
            key_version="test-v1",
        )

        with self.assertRaises(FrozenInstanceError):
            fingerprint.key_version = "other"
