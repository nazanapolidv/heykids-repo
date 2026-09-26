from django.test import SimpleTestCase

from modules.moderation.dto import ModerationDetection
from modules.moderation.engine import (
    POLICY_VERSION,
    combine_detections,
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


def detection(
    *,
    rule_code="TEST_RULE_V1",
    category=ModerationCategory.VERBAL_AGGRESSION,
    delivery_effect=DeliveryDecision.ALLOW_WITH_FLAG,
    protection_level=ProtectionLevel.ORDINARY_SIGNAL,
):
    return ModerationDetection(
        category=category,
        rule_code=rule_code,
        delivery_effect=delivery_effect,
        protection_level=protection_level,
    )


class ModerationEngineTests(SimpleTestCase):
    def test_empty_detections_allow_without_signal(self):
        result = combine_detections(
            policy_scope=PolicyScope.CHILD_TO_CHILD,
            detections=(),
        )

        self.assertEqual(
            result.delivery_decision,
            DeliveryDecision.ALLOW,
        )
        self.assertEqual(
            result.protection_level,
            ProtectionLevel.NONE,
        )
        self.assertEqual(result.detections, ())
        self.assertEqual(
            result.policy_version,
            POLICY_VERSION,
        )

    def test_ordinary_flag_is_preserved(self):
        result = combine_detections(
            policy_scope=PolicyScope.CHILD_TO_CHILD,
            detections=(detection(),),
        )

        self.assertEqual(
            result.delivery_decision,
            DeliveryDecision.ALLOW_WITH_FLAG,
        )
        self.assertEqual(
            result.protection_level,
            ProtectionLevel.ORDINARY_SIGNAL,
        )

    def test_priority_flag_is_preserved(self):
        result = combine_detections(
            policy_scope=PolicyScope.CHILD_TO_CHILD,
            detections=(
                detection(
                    protection_level=(
                        ProtectionLevel.PRIORITY_SIGNAL
                    ),
                ),
            ),
        )

        self.assertEqual(
            result.delivery_decision,
            DeliveryDecision.ALLOW_WITH_FLAG,
        )
        self.assertEqual(
            result.protection_level,
            ProtectionLevel.PRIORITY_SIGNAL,
        )

    def test_block_with_ordinary_signal(self):
        result = combine_detections(
            policy_scope=PolicyScope.CHILD_TO_CHILD,
            detections=(
                detection(
                    delivery_effect=DeliveryDecision.BLOCK,
                ),
            ),
        )

        self.assertEqual(
            result.delivery_decision,
            DeliveryDecision.BLOCK,
        )
        self.assertEqual(
            result.protection_level,
            ProtectionLevel.ORDINARY_SIGNAL,
        )

    def test_block_with_priority_signal(self):
        result = combine_detections(
            policy_scope=PolicyScope.CHILD_TO_CHILD,
            detections=(
                detection(
                    delivery_effect=DeliveryDecision.BLOCK,
                    protection_level=(
                        ProtectionLevel.PRIORITY_SIGNAL
                    ),
                ),
            ),
        )

        self.assertEqual(
            result.delivery_decision,
            DeliveryDecision.BLOCK,
        )
        self.assertEqual(
            result.protection_level,
            ProtectionLevel.PRIORITY_SIGNAL,
        )

    def test_block_wins_over_allow_with_flag(self):
        result = combine_detections(
            policy_scope=PolicyScope.CHILD_TO_CHILD,
            detections=(
                detection(
                    rule_code="FLAG_V1",
                ),
                detection(
                    rule_code="BLOCK_V1",
                    delivery_effect=DeliveryDecision.BLOCK,
                ),
            ),
        )

        self.assertEqual(
            result.delivery_decision,
            DeliveryDecision.BLOCK,
        )

    def test_priority_signal_survives_ordinary_block(self):
        result = combine_detections(
            policy_scope=PolicyScope.CHILD_TO_CHILD,
            detections=(
                detection(
                    rule_code="BLOCK_V1",
                    delivery_effect=DeliveryDecision.BLOCK,
                ),
                detection(
                    rule_code="HELP_V1",
                    category=(
                        ModerationCategory.CHILD_VULNERABILITY
                    ),
                    protection_level=(
                        ProtectionLevel.PRIORITY_SIGNAL
                    ),
                ),
            ),
        )

        self.assertEqual(
            result.delivery_decision,
            DeliveryDecision.BLOCK,
        )
        self.assertEqual(
            result.protection_level,
            ProtectionLevel.PRIORITY_SIGNAL,
        )

    def test_all_detections_are_preserved(self):
        first = detection(
            rule_code="FIRST_V1",
        )
        second = detection(
            rule_code="SECOND_V1",
            delivery_effect=DeliveryDecision.BLOCK,
        )

        result = combine_detections(
            policy_scope=PolicyScope.CHILD_TO_CHILD,
            detections=(first, second),
        )

        self.assertEqual(
            tuple(
                item.rule_code
                for item in result.detections
            ),
            ("FIRST_V1", "SECOND_V1"),
        )

    def test_valid_string_scope_is_canonicalized(self):
        result = combine_detections(
            policy_scope="CHILD_TO_GUARDIAN",
            detections=(),
        )

        self.assertEqual(
            result.policy_scope,
            PolicyScope.CHILD_TO_GUARDIAN,
        )

    def test_invalid_policy_scope_is_rejected(self):
        with self.assertRaises(
            ModerationValidationError
        ):
            combine_detections(
                policy_scope="INVALID",
                detections=(),
            )

    def test_empty_policy_version_is_rejected(self):
        with self.assertRaises(
            ModerationValidationError
        ):
            combine_detections(
                policy_scope=PolicyScope.CHILD_TO_CHILD,
                detections=(),
                policy_version="   ",
            )

    def test_overlong_policy_version_is_rejected(self):
        with self.assertRaises(
            ModerationValidationError
        ):
            combine_detections(
                policy_scope=PolicyScope.CHILD_TO_CHILD,
                detections=(),
                policy_version="v" * 65,
            )

    def test_invalid_category_is_rejected(self):
        with self.assertRaises(
            ModerationValidationError
        ):
            combine_detections(
                policy_scope=PolicyScope.CHILD_TO_CHILD,
                detections=(
                    detection(
                        category="INVALID",
                    ),
                ),
            )

    def test_detection_cannot_declare_allow(self):
        with self.assertRaises(
            ModerationValidationError
        ):
            combine_detections(
                policy_scope=PolicyScope.CHILD_TO_CHILD,
                detections=(
                    detection(
                        delivery_effect=DeliveryDecision.ALLOW,
                    ),
                ),
            )

    def test_detection_cannot_declare_none_protection(self):
        with self.assertRaises(
            ModerationValidationError
        ):
            combine_detections(
                policy_scope=PolicyScope.CHILD_TO_CHILD,
                detections=(
                    detection(
                        protection_level=ProtectionLevel.NONE,
                    ),
                ),
            )

    def test_empty_rule_code_is_rejected(self):
        with self.assertRaises(
            ModerationValidationError
        ):
            combine_detections(
                policy_scope=PolicyScope.CHILD_TO_CHILD,
                detections=(
                    detection(
                        rule_code="   ",
                    ),
                ),
            )

    def test_overlong_rule_code_is_rejected(self):
        with self.assertRaises(
            ModerationValidationError
        ):
            combine_detections(
                policy_scope=PolicyScope.CHILD_TO_CHILD,
                detections=(
                    detection(
                        rule_code="R" * 97,
                    ),
                ),
            )

    def test_duplicate_rule_code_is_rejected(self):
        with self.assertRaises(
            ModerationValidationError
        ):
            combine_detections(
                policy_scope=PolicyScope.CHILD_TO_CHILD,
                detections=(
                    detection(
                        rule_code="DUPLICATE_V1",
                    ),
                    detection(
                        rule_code="DUPLICATE_V1",
                        delivery_effect=DeliveryDecision.BLOCK,
                    ),
                ),
            )

    def test_non_detection_item_is_rejected(self):
        with self.assertRaises(
            ModerationValidationError
        ):
            combine_detections(
                policy_scope=PolicyScope.CHILD_TO_CHILD,
                detections=("not-a-detection",),
            )
