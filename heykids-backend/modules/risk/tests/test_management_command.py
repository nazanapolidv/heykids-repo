import uuid
from datetime import timedelta
from io import StringIO
from types import SimpleNamespace
from unittest.mock import patch

from django.core.management import (
    CommandError,
    call_command,
)
from django.test import TestCase
from django.utils import timezone

from modules.accounts.models import User
from modules.contacts.models import ContactPair
from modules.messaging.models import (
    Conversation,
    ConversationType,
)
from modules.moderation.enums import (
    DeliveryDecision,
    ModerationCategory,
    PolicyScope,
    ProtectionLevel,
)
from modules.moderation.models import (
    ModerationDecision,
    ModerationSignal,
)
from modules.risk.models import (
    RiskAssessment,
    RiskEvidence,
)


class ProcessPendingRiskCommandTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        child_one = User.objects.create_child(
            alias="m6.command.child.one",
        )
        child_two = User.objects.create_child(
            alias="m6.command.child.two",
        )

        ordered = sorted(
            (child_one, child_two),
            key=lambda user: user.id.int,
        )

        cls.child_a = ordered[0]
        cls.child_b = ordered[1]

        cls.pair = ContactPair.objects.create(
            child_a=cls.child_a,
            child_b=cls.child_b,
        )

        cls.conversation = Conversation.objects.create(
            conversation_type=(
                ConversationType.CHILD_CHILD
            ),
            pair=cls.pair,
        )

    def _create_decision(
        self,
        *,
        created_at=None,
    ):
        decision = ModerationDecision.objects.create(
            conversation=self.conversation,
            sender=self.child_a,
            client_message_id=uuid.uuid4(),
            policy_scope=PolicyScope.CHILD_TO_CHILD,
            delivery_decision=DeliveryDecision.BLOCK,
            protection_level=(
                ProtectionLevel.ORDINARY_SIGNAL
            ),
            policy_version="m5-v1",
            body_fingerprint=b"c" * 32,
            fingerprint_key_version="test-v1",
            message=None,
        )

        if created_at is not None:
            ModerationDecision.objects.filter(
                pk=decision.pk
            ).update(
                created_at=created_at
            )
            decision.refresh_from_db()

        return decision

    def _create_signal(
        self,
        *,
        decision,
        rule_code="THREAT_DIRECT_PHYSICAL_V1",
    ):
        return ModerationSignal.objects.create(
            decision=decision,
            category=(
                ModerationCategory.THREATS_AND_INTIMIDATION
            ),
            rule_code=rule_code,
            delivery_effect=DeliveryDecision.BLOCK,
            protection_level=(
                ProtectionLevel.ORDINARY_SIGNAL
            ),
        )

    def _run(self, *, limit):
        stdout = StringIO()

        call_command(
            "process_pending_risk",
            limit=limit,
            stdout=stdout,
        )

        return stdout.getvalue().strip()

    def test_command_excludes_decisions_without_signals(
        self,
    ):
        without_signal = self._create_decision()

        with patch(
            "modules.risk.management.commands."
            "process_pending_risk."
            "process_moderation_decision"
        ) as processor:
            output = self._run(limit=10)

        processor.assert_not_called()

        self.assertEqual(
            output,
            (
                "candidatas=0 "
                "creadas=0 "
                "replays=0 "
                "fallidas=0"
            ),
        )

        self.assertTrue(
            ModerationDecision.objects.filter(
                pk=without_signal.pk
            ).exists()
        )

    def test_command_orders_candidates_and_applies_limit(
        self,
    ):
        base = timezone.now()

        oldest = self._create_decision(
            created_at=base - timedelta(hours=2)
        )
        tied_one = self._create_decision(
            created_at=base - timedelta(hours=1)
        )
        tied_two = self._create_decision(
            created_at=base - timedelta(hours=1)
        )

        for decision in (
            oldest,
            tied_one,
            tied_two,
        ):
            self._create_signal(
                decision=decision
            )

        expected_tied = sorted(
            (tied_one, tied_two),
            key=lambda decision: decision.pk.int,
        )

        expected = [
            oldest.pk,
            expected_tied[0].pk,
        ]

        with patch(
            "modules.risk.management.commands."
            "process_pending_risk."
            "process_moderation_decision",
            return_value=SimpleNamespace(
                created=True
            ),
        ) as processor:
            output = self._run(limit=2)

        self.assertEqual(
            [
                call.args[0]
                for call in processor.call_args_list
            ],
            expected,
        )

        self.assertEqual(
            output,
            (
                "candidatas=2 "
                "creadas=2 "
                "replays=0 "
                "fallidas=0"
            ),
        )

    def test_multiple_signals_do_not_duplicate_candidate(
        self,
    ):
        decision = self._create_decision()

        self._create_signal(
            decision=decision,
        )
        self._create_signal(
            decision=decision,
            rule_code="THREAT_DIRECT_KILL_V1",
        )

        with patch(
            "modules.risk.management.commands."
            "process_pending_risk."
            "process_moderation_decision",
            return_value=SimpleNamespace(
                created=False
            ),
        ) as processor:
            output = self._run(limit=10)

        processor.assert_called_once_with(
            decision.pk
        )

        self.assertEqual(
            output,
            (
                "candidatas=1 "
                "creadas=0 "
                "replays=1 "
                "fallidas=0"
            ),
        )

    def test_failed_candidate_does_not_stop_batch(
        self,
    ):
        base = timezone.now()

        first = self._create_decision(
            created_at=base - timedelta(hours=2)
        )
        second = self._create_decision(
            created_at=base - timedelta(hours=1)
        )

        self._create_signal(
            decision=first
        )
        self._create_signal(
            decision=second
        )

        with patch(
            "modules.risk.management.commands."
            "process_pending_risk."
            "process_moderation_decision",
            side_effect=[
                RuntimeError(
                    "forced recovery failure"
                ),
                SimpleNamespace(
                    created=True
                ),
            ],
        ) as processor, patch(
            "modules.risk.management.commands."
            "process_pending_risk.logger"
        ) as logger:
            output = self._run(limit=10)

        self.assertEqual(
            processor.call_count,
            2,
        )

        self.assertEqual(
            [
                call.args[0]
                for call in processor.call_args_list
            ],
            [
                first.pk,
                second.pk,
            ],
        )

        logger.error.assert_called_once()
        logger.exception.assert_not_called()

        self.assertEqual(
            output,
            (
                "candidatas=2 "
                "creadas=1 "
                "replays=0 "
                "fallidas=1"
            ),
        )

    def test_real_recovery_then_replay_is_safe(
        self,
    ):
        decision = self._create_decision()

        self._create_signal(
            decision=decision
        )

        first_output = self._run(
            limit=10
        )

        self.assertEqual(
            first_output,
            (
                "candidatas=1 "
                "creadas=1 "
                "replays=0 "
                "fallidas=0"
            ),
        )

        self.assertTrue(
            RiskEvidence.objects.filter(
                source_signal__decision=decision
            ).exists()
        )

        self.assertTrue(
            RiskAssessment.objects.filter(
                trigger_decision=decision
            ).exists()
        )

        evidence_count = RiskEvidence.objects.count()
        assessment_count = (
            RiskAssessment.objects.count()
        )

        second_output = self._run(
            limit=10
        )

        self.assertEqual(
            second_output,
            (
                "candidatas=1 "
                "creadas=0 "
                "replays=1 "
                "fallidas=0"
            ),
        )

        self.assertEqual(
            RiskEvidence.objects.count(),
            evidence_count,
        )
        self.assertEqual(
            RiskAssessment.objects.count(),
            assessment_count,
        )

    def test_unexpected_error_log_does_not_expose_exception_message(
        self,
    ):
        decision = self._create_decision()
        self._create_signal(
            decision=decision
        )

        sensitive_marker = (
            "SENSITIVE_RECOVERY_LOG_SENTINEL"
        )

        with patch(
            "modules.risk.management.commands."
            "process_pending_risk."
            "process_moderation_decision",
            side_effect=RuntimeError(
                sensitive_marker
            ),
        ):
            with self.assertLogs(
                "modules.risk.management.commands."
                "process_pending_risk",
                level="ERROR",
            ) as captured:
                output = self._run(
                    limit=10
                )

        logged = "\n".join(
            captured.output
        )

        self.assertIn(
            str(decision.pk),
            logged,
        )
        self.assertIn(
            "RuntimeError",
            logged,
        )
        self.assertNotIn(
            sensitive_marker,
            logged,
        )

        self.assertEqual(
            output,
            (
                "candidatas=1 "
                "creadas=0 "
                "replays=0 "
                "fallidas=1"
            ),
        )

    def test_limit_must_be_positive(self):
        with self.assertRaises(
            CommandError
        ):
            self._run(limit=0)

        with self.assertRaises(
            CommandError
        ):
            self._run(limit=-1)
