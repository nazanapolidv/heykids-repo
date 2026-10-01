from dataclasses import FrozenInstanceError
from datetime import datetime, timezone
from uuid import UUID

from django.apps import apps
from django.test import SimpleTestCase

from modules.moderation.enums import (
    ModerationCategory,
    PolicyScope,
    ProtectionLevel,
)
from modules.risk import (
    RISK_NORMALIZATION_VERSION,
    RISK_POLICY_VERSION,
)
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
    RiskConfigurationError,
    RiskDomainError,
    RiskIdempotencyConflictError,
    RiskPolicyCompatibilityError,
    RiskStateError,
    RiskValidationError,
)


class RiskDomainContractTests(SimpleTestCase):
    def _perspective(self):
        return RiskPerspective(
            source_signal_id=UUID(
                "00000000-0000-0000-0000-000000000001"
            ),
            source_decision_id=UUID(
                "00000000-0000-0000-0000-000000000002"
            ),
            subject_child_id=UUID(
                "00000000-0000-0000-0000-000000000003"
            ),
            message_sender_id=UUID(
                "00000000-0000-0000-0000-000000000003"
            ),
            counterparty_id=UUID(
                "00000000-0000-0000-0000-000000000004"
            ),
            perspective_role=RiskPerspectiveRole.SELF_REPORTED,
            correlation_family=(
                RiskCorrelationFamily.CHILD_VULNERABILITY
            ),
            policy_scope=PolicyScope.CHILD_TO_CHILD,
            category=ModerationCategory.CHILD_VULNERABILITY,
            rule_code="VULNERABILITY_SELF_HARM_V1",
            protection_level=ProtectionLevel.PRIORITY_SIGNAL,
            occurred_at=datetime(
                2026,
                9,
                28,
                12,
                0,
                tzinfo=timezone.utc,
            ),
        )

    def test_risk_app_is_registered(self):
        config = apps.get_app_config("risk")

        self.assertEqual(config.name, "modules.risk")
        self.assertEqual(config.label, "risk")

    def test_expected_enum_values_are_stable(self):
        self.assertEqual(
            RiskPerspectiveRole.SELF_REPORTED,
            "SELF_REPORTED",
        )
        self.assertEqual(
            RiskPerspectiveRole.TARGET,
            "TARGET",
        )
        self.assertEqual(
            RiskPerspectiveRole.ACTOR,
            "ACTOR",
        )
        self.assertEqual(
            RiskPerspectiveRole.INVOLVED,
            "INVOLVED",
        )
        self.assertEqual(
            RiskCorrelationFamily.DIRECT_THREAT,
            "DIRECT_THREAT",
        )
        self.assertEqual(
            RiskCorrelationFamily.PERSONAL_INFORMATION,
            "PERSONAL_INFORMATION",
        )
        self.assertEqual(
            RiskCorrelationFamily.SEXUAL_REQUEST,
            "SEXUAL_REQUEST",
        )
        self.assertEqual(
            RiskCorrelationFamily.CHILD_VULNERABILITY,
            "CHILD_VULNERABILITY",
        )
        self.assertEqual(
            RiskOutcome.NO_ESCALATION,
            "NO_ESCALATION",
        )
        self.assertEqual(
            RiskOutcome.ESCALATED,
            "ESCALATED",
        )

    def test_version_contract_is_stable(self):
        self.assertEqual(
            RISK_NORMALIZATION_VERSION,
            "risk-normalization-v1",
        )
        self.assertEqual(
            RISK_POLICY_VERSION,
            "risk-policy-v1",
        )

    def test_perspective_is_immutable(self):
        perspective = self._perspective()

        with self.assertRaises(FrozenInstanceError):
            perspective.rule_code = "OTHER"

    def test_evaluation_is_immutable_and_preserves_evidence(self):
        perspective = self._perspective()
        evaluation = RiskEvaluation(
            outcome=RiskOutcome.NO_ESCALATION,
            assessment_rule_code="M5_PRIORITY_DIRECT_PATH_V1",
            window_start=perspective.occurred_at,
            window_end=perspective.occurred_at,
            selected_evidence=(perspective,),
        )

        self.assertEqual(
            evaluation.selected_evidence,
            (perspective,),
        )

        with self.assertRaises(FrozenInstanceError):
            evaluation.outcome = RiskOutcome.ESCALATED

    def test_exception_hierarchy_is_stable(self):
        direct_domain_errors = (
            RiskValidationError,
            RiskConfigurationError,
            RiskStateError,
            RiskIdempotencyConflictError,
        )

        for exception_class in direct_domain_errors:
            self.assertTrue(
                issubclass(exception_class, RiskDomainError)
            )

        self.assertTrue(
            issubclass(
                RiskPolicyCompatibilityError,
                RiskConfigurationError,
            )
        )
        self.assertTrue(
            issubclass(
                RiskPolicyCompatibilityError,
                RiskDomainError,
            )
        )
