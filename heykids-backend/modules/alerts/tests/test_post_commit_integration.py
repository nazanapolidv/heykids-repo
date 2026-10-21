"""M7.4-3B1: único callback, independencia M5 y complemento M6."""

import uuid
from unittest.mock import patch

from django.test import TestCase

from modules.alerts.integration import (
    process_alerts_and_risk_after_commit,
    schedule_alerts_and_risk_after_commit,
)
from modules.alerts.models import Alert, AlertEvidence
from modules.messaging.crypto import EnvKeyProvider
from modules.messaging.models import Conversation, Message
from modules.messaging.tests.test_m5_child_adult_moderation import (
    ChildAdultModerationFixtureMixin,
)
from modules.messaging.exceptions import MessageBlockedError
from modules.messaging.services import send_message
from modules.messaging.tests.test_m5_child_child_moderation import (
    ChildChildModerationFixtureMixin,
)
from modules.moderation.models import ModerationDecision
from modules.risk import RISK_NORMALIZATION_VERSION, RISK_POLICY_VERSION
from modules.risk.enums import RiskOutcome
from modules.risk.models import RiskAssessment
from modules.risk.normalization import normalize_moderation_signal

PRIORITY_TEXT = "Me dijo: te voy a matar"
BLOCKED_TEXT = "Te voy a matar"


class AlertsRiskPostCommitUnitTests(TestCase):
    def test_one_robust_callback_is_registered(self):
        with self.captureOnCommitCallbacks(execute=False) as callbacks:
            schedule_alerts_and_risk_after_commit(decision_id=uuid.uuid4())
        self.assertEqual(len(callbacks), 1)

    def test_pipeline_executes_m5_before_risk_before_m6(self):
        calls = []

        def materialize(*, decision_id):
            calls.append("m7")

        def risk(*, decision_id):
            calls.append("risk")
            return True

        with patch(
            "modules.alerts.integration.materialize_alerts_for_decision",
            side_effect=materialize,
        ) as alerts_processor, patch(
            "modules.alerts.integration.process_risk_after_commit",
            side_effect=risk,
        ) as risk_processor:
            result = process_alerts_and_risk_after_commit(decision_id=uuid.uuid4())

        self.assertTrue(result)
        self.assertEqual(calls, ["m7", "risk", "m7"])
        self.assertEqual(alerts_processor.call_count, 2)
        risk_processor.assert_called_once()

    def test_risk_failure_does_not_skip_m5_or_late_m6(self):
        with patch(
            "modules.alerts.integration.materialize_alerts_for_decision"
        ) as alerts_processor, patch(
            "modules.alerts.integration.process_risk_after_commit",
            return_value=False,
        ):
            result = process_alerts_and_risk_after_commit(decision_id=uuid.uuid4())

        self.assertFalse(result)
        self.assertEqual(alerts_processor.call_count, 2)

    def test_first_m7_failure_does_not_skip_risk_and_second_attempt(self):
        with patch(
            "modules.alerts.integration.materialize_alerts_for_decision",
            side_effect=[RuntimeError("contenido sensible sintético"), None],
        ) as alerts_processor, patch(
            "modules.alerts.integration.process_risk_after_commit",
            return_value=True,
        ) as risk_processor, patch(
            "modules.alerts.integration.logger"
        ) as logger:
            result = process_alerts_and_risk_after_commit(decision_id=uuid.uuid4())

        self.assertFalse(result)
        self.assertEqual(alerts_processor.call_count, 2)
        risk_processor.assert_called_once()
        logger.error.assert_called_once()
        self.assertNotIn("contenido sensible sintético", str(logger.error.call_args))

    def test_second_m7_failure_does_not_escape(self):
        with patch(
            "modules.alerts.integration.materialize_alerts_for_decision",
            side_effect=[None, ValueError("fallo simulado")],
        ), patch(
            "modules.alerts.integration.process_risk_after_commit",
            return_value=True,
        ) as risk_processor, patch(
            "modules.alerts.integration.logger"
        ) as logger:
            result = process_alerts_and_risk_after_commit(decision_id=uuid.uuid4())

        self.assertFalse(result)
        risk_processor.assert_called_once()
        logger.error.assert_called_once()

    def test_unexpected_risk_exception_isolated_from_m7(self):
        with patch(
            "modules.alerts.integration.materialize_alerts_for_decision"
        ) as alerts_processor, patch(
            "modules.alerts.integration.process_risk_after_commit",
            side_effect=RuntimeError("detalle privado"),
        ), patch("modules.alerts.integration.logger") as logger:
            result = process_alerts_and_risk_after_commit(decision_id=uuid.uuid4())

        self.assertFalse(result)
        self.assertEqual(alerts_processor.call_count, 2)
        logger.error.assert_called_once()
        self.assertNotIn("detalle privado", str(logger.error.call_args))


class AlertsRiskPostCommitMessagingTests(ChildChildModerationFixtureMixin, TestCase):
    fixture_prefix = "m7.3b1.cc"

    def setUp(self):
        self.provider = EnvKeyProvider()

    def _send(self, *, body, identifier=None):
        return send_message(
            conversation_id=self.conversation.pk,
            sender=self.child_a,
            body=body,
            client_message_id=identifier or uuid.uuid4(),
            key_provider=self.provider,
        )

    def test_priority_materializes_despite_risk_failure(self):
        with patch(
            "modules.alerts.integration.process_risk_after_commit",
            return_value=False,
        ) as risk, patch(
            "modules.messaging.services.dispatch_message_created"
        ):
            with self.captureOnCommitCallbacks(execute=True) as callbacks:
                result = self._send(body=PRIORITY_TEXT)

        risk.assert_called_once()
        self.assertEqual(len(callbacks), 2)  # Orquestación + realtime.
        decision = ModerationDecision.objects.get(message=result.message)
        self.assertTrue(Alert.objects.filter(trigger_decision=decision).exists())
        self.assertTrue(AlertEvidence.objects.filter(
            alert__trigger_decision=decision,
            moderation_signal__isnull=False,
        ).exists())
        self.assertFalse(AlertEvidence.objects.filter(
            alert__trigger_decision=decision,
            risk_assessment__isnull=False,
        ).exists())

    def test_block_registers_only_one_callback(self):
        with patch(
            "modules.alerts.integration.process_risk_after_commit",
            return_value=False,
        ), self.captureOnCommitCallbacks(execute=True) as callbacks:
            with self.assertRaises(MessageBlockedError):
                self._send(body=BLOCKED_TEXT)
        self.assertEqual(len(callbacks), 1)
        self.assertTrue(ModerationDecision.objects.filter(message__isnull=True).exists())

    def test_replay_does_not_schedule_again_or_duplicate_alert(self):
        identifier = uuid.uuid4()
        with patch(
            "modules.alerts.integration.process_risk_after_commit",
            return_value=False,
        ), patch("modules.messaging.services.dispatch_message_created"):
            with self.captureOnCommitCallbacks(execute=True):
                first = self._send(body=PRIORITY_TEXT, identifier=identifier)
            before = set(Alert.objects.values_list("pk", flat=True))
            with self.captureOnCommitCallbacks(execute=True) as replay_callbacks:
                second = self._send(body=PRIORITY_TEXT, identifier=identifier)

        self.assertTrue(first.created)
        self.assertFalse(second.created)
        self.assertEqual(len(replay_callbacks), 0)
        self.assertEqual(before, set(Alert.objects.values_list("pk", flat=True)))

    def test_later_m6_escalation_enriches_original_m5_alert(self):
        with patch(
            "modules.alerts.integration.process_risk_after_commit",
            return_value=False,
        ), patch("modules.messaging.services.dispatch_message_created"):
            with self.captureOnCommitCallbacks(execute=True):
                sent = self._send(body=PRIORITY_TEXT)
        decision = ModerationDecision.objects.get(message=sent.message)
        original_ids = set(Alert.objects.values_list("pk", flat=True))
        self.assertTrue(original_ids)
        signal = decision.signals.filter(protection_level="PRIORITY_SIGNAL").first()
        self.assertIsNotNone(signal)
        perspective = next(iter(normalize_moderation_signal(signal)))
        assessment = RiskAssessment.objects.create(
            trigger_decision=decision,
            subject_child_id=perspective.subject_child_id,
            counterparty_id=perspective.counterparty_id,
            perspective_role=perspective.perspective_role,
            correlation_family=perspective.correlation_family,
            normalization_version=RISK_NORMALIZATION_VERSION,
            policy_version=RISK_POLICY_VERSION,
            outcome=RiskOutcome.ESCALATED,
            assessment_rule_code="M7_POSTCOMMIT_TEST_V1",
            window_start=decision.created_at,
            window_end=decision.created_at,
        )

        with patch(
            "modules.alerts.integration.process_risk_after_commit",
            return_value=True,
        ) as risk:
            result = process_alerts_and_risk_after_commit(decision_id=decision.pk)
            again = process_alerts_and_risk_after_commit(decision_id=decision.pk)

        self.assertTrue(result)
        self.assertTrue(again)
        self.assertEqual(risk.call_count, 2)
        self.assertEqual(original_ids, set(Alert.objects.values_list("pk", flat=True)))
        self.assertEqual(AlertEvidence.objects.filter(risk_assessment=assessment).count(), 1)



class AlertsRiskPostCommitChildAdultTests(
    ChildAdultModerationFixtureMixin,
    TestCase,
):
    fixture_prefix = "m7.3b1.ca"

    def setUp(self):
        self.create_fixture(prefix=self.fixture_prefix)
        self.double_guardianship()
        self.conversation = self.resolve_guardian_conversation()

    def _send(self, *, body, identifier=None):
        return self.send(
            self.conversation,
            sender=self.child,
            body=body,
            client_message_id=identifier or uuid.uuid4(),
        )

    def test_child_adult_priority_materializes_after_commit(self):
        with patch(
            "modules.alerts.integration.process_risk_after_commit",
            return_value=False,
        ) as risk, patch(
            "modules.messaging.adult_message_services."
            "dispatch_message_created"
        ):
            with self.captureOnCommitCallbacks(
                execute=True
            ) as callbacks:
                result = self._send(body=PRIORITY_TEXT)

                decision = ModerationDecision.objects.get(
                    message=result.message,
                )
                self.assertFalse(
                    Alert.objects.filter(
                        trigger_decision=decision,
                    ).exists()
                )

        self.assertTrue(result.created)
        self.assertEqual(len(callbacks), 2)
        risk.assert_called_once()

        self.assertTrue(
            Alert.objects.filter(
                trigger_decision=decision,
            ).exists()
        )
        self.assertTrue(
            AlertEvidence.objects.filter(
                alert__trigger_decision=decision,
                moderation_signal__isnull=False,
            ).exists()
        )

    def test_child_adult_replay_does_not_duplicate_alerts(self):
        identifier = uuid.uuid4()

        with patch(
            "modules.alerts.integration.process_risk_after_commit",
            return_value=False,
        ) as risk, patch(
            "modules.messaging.adult_message_services."
            "dispatch_message_created"
        ):
            with self.captureOnCommitCallbacks(execute=True):
                first = self._send(
                    body=PRIORITY_TEXT,
                    identifier=identifier,
                )

            before = set(
                Alert.objects.values_list("pk", flat=True)
            )

            self.assertTrue(before)

            with self.captureOnCommitCallbacks(
                execute=True
            ) as replay_callbacks:
                second = self._send(
                    body=PRIORITY_TEXT,
                    identifier=identifier,
                )

        self.assertTrue(first.created)
        self.assertFalse(second.created)
        self.assertEqual(first.message.pk, second.message.pk)
        self.assertEqual(len(replay_callbacks), 0)
        self.assertEqual(risk.call_count, 1)
        self.assertEqual(
            before,
            set(Alert.objects.values_list("pk", flat=True)),
        )

    def test_child_adult_rollback_discards_alert_callback(self):
        original_save = Conversation.save

        def fail_before_commit(instance, *args, **kwargs):
            if (
                instance.pk == self.conversation.pk
                and instance.next_message_sequence == 2
            ):
                raise RuntimeError("rollback sintético")

            return original_save(instance, *args, **kwargs)

        with patch(
            "modules.alerts.integration.process_risk_after_commit"
        ) as risk, patch(
            "modules.messaging.adult_message_services."
            "dispatch_message_created"
        ) as realtime:
            with self.captureOnCommitCallbacks(
                execute=True
            ) as callbacks:
                with patch.object(
                    Conversation,
                    "save",
                    new=fail_before_commit,
                ):
                    with self.assertRaisesRegex(
                        RuntimeError,
                        "rollback sintético",
                    ):
                        self._send(body=PRIORITY_TEXT)

        self.assertEqual(len(callbacks), 0)
        risk.assert_not_called()
        realtime.assert_not_called()

        self.assertFalse(Message.objects.exists())
        self.assertFalse(ModerationDecision.objects.exists())
        self.assertFalse(Alert.objects.exists())
        self.assertFalse(AlertEvidence.objects.exists())
