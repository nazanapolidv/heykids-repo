"""M7.4-3A: fuentes M5/M6, atribución, atomicidad e idempotencia."""

import uuid
from unittest.mock import patch

from django.test import TestCase

from modules.accounts.models import User
from modules.alerts.materialization_services import (
    AlertMaterializationStateError,
    materialize_alerts_for_decision,
)
from modules.alerts.models import (
    Alert,
    AlertAudienceCapture,
    AlertEvidence,
    AlertRecipient,
)
from modules.messaging.crypto import EnvKeyProvider
from modules.messaging.exceptions import MessageBlockedError
from modules.messaging.services import send_message
from modules.messaging.tests.test_m5_child_adult_moderation import (
    ChildAdultModerationFixtureMixin,
)
from modules.messaging.tests.test_m5_child_child_moderation import (
    ChildChildModerationFixtureMixin,
)
from modules.moderation.enums import ProtectionLevel
from modules.moderation.models import ModerationDecision
from modules.risk import RISK_NORMALIZATION_VERSION, RISK_POLICY_VERSION
from modules.risk.enums import RiskOutcome
from modules.risk.models import RiskAssessment
from modules.risk.normalization import normalize_moderation_signal


PRIORITY_TEXT = "Me dijo: te voy a matar"
BLOCKED_TEXT = "Te voy a matar"


def _make_assessment(decision, perspective, *, outcome):
    """Evaluación M6 sintética para probar el consumidor M7 aisladamente."""
    return RiskAssessment.objects.create(
        trigger_decision=decision,
        subject_child_id=perspective.subject_child_id,
        counterparty_id=perspective.counterparty_id,
        perspective_role=perspective.perspective_role,
        correlation_family=perspective.correlation_family,
        normalization_version=RISK_NORMALIZATION_VERSION,
        policy_version=RISK_POLICY_VERSION,
        outcome=outcome,
        assessment_rule_code="M7_TEST_ASSESSMENT_V1",
        window_start=decision.created_at,
        window_end=decision.created_at,
    )


class ChildChildMaterializationTests(ChildChildModerationFixtureMixin, TestCase):
    fixture_prefix = "m7.mat.cc"

    def setUp(self):
        self.provider = EnvKeyProvider()

    def _send(self, body, identifier=None):
        return send_message(
            conversation_id=self.conversation.pk,
            sender=self.child_a,
            body=body,
            client_message_id=identifier or uuid.uuid4(),
            key_provider=self.provider,
        )

    def test_no_signals_do_not_generate_alerts(self):
        sent = self._send("Hola")
        decision = ModerationDecision.objects.get(message=sent.message)
        result = materialize_alerts_for_decision(decision_id=decision.pk)
        self.assertEqual(result.alert_ids, ())
        self.assertEqual(result.created_alerts, 0)
        self.assertFalse(Alert.objects.exists())

    def test_offensive_message_is_delivered_and_escalated_risk_creates_alerts(self):
        sent = self._send("sos un boludo")
        decision = ModerationDecision.objects.get(message=sent.message)
        signal = decision.signals.get(rule_code="VERBAL_AGGRESSION_LEXICON_V1")
        self.assertEqual(signal.protection_level, ProtectionLevel.ORDINARY_SIGNAL)
        perspectives = normalize_moderation_signal(signal)
        self.assertEqual(len(perspectives), 2)
        for perspective in perspectives:
            _make_assessment(decision, perspective, outcome=RiskOutcome.ESCALATED)

        result = materialize_alerts_for_decision(decision_id=decision.pk)
        self.assertEqual(result.created_alerts, 2)
        self.assertEqual(
            set(Alert.objects.values_list("subject_child_id", flat=True)),
            {perspective.subject_child_id for perspective in perspectives},
        )
        self.assertEqual(
            AlertEvidence.objects.filter(risk_assessment__isnull=False).count(), 2,
        )

    def test_priority_m5_uses_normalized_subjects_not_all_captured_children(self):
        sent = self._send(PRIORITY_TEXT)
        decision = ModerationDecision.objects.get(message=sent.message)
        priority_signals = list(decision.signals.filter(
            protection_level=ProtectionLevel.PRIORITY_SIGNAL
        ))
        self.assertTrue(priority_signals)
        expected = {
            perspective.subject_child_id
            for signal in priority_signals
            for perspective in normalize_moderation_signal(signal)
        }
        self.assertEqual(AlertAudienceCapture.objects.filter(
            moderation_decision=decision
        ).count(), 2)
        result = materialize_alerts_for_decision(decision_id=decision.pk)
        self.assertEqual(set(Alert.objects.values_list("subject_child_id", flat=True)), expected)
        self.assertEqual(result.created_alerts, len(expected))
        self.assertEqual(AlertRecipient.objects.count(), 0)
        self.assertEqual(
            set(AlertEvidence.objects.values_list("moderation_signal_id", flat=True)),
            {signal.pk for signal in priority_signals},
        )

    def test_blocked_ordinary_m5_needs_escalated_m6_to_generate_alert(self):
        identifier = uuid.uuid4()
        with self.assertRaises(MessageBlockedError):
            self._send(BLOCKED_TEXT, identifier)
        decision = ModerationDecision.objects.get(client_message_id=identifier)
        first = materialize_alerts_for_decision(decision_id=decision.pk)
        self.assertEqual(first.alert_ids, ())
        signal = decision.signals.get(rule_code="THREAT_DIRECT_KILL_V1")
        self.assertEqual(signal.protection_level, ProtectionLevel.ORDINARY_SIGNAL)
        perspective = normalize_moderation_signal(signal)[0]
        assessment = _make_assessment(decision, perspective, outcome=RiskOutcome.ESCALATED)
        second = materialize_alerts_for_decision(decision_id=decision.pk)
        self.assertEqual(second.created_alerts, 1)
        alert = Alert.objects.get()
        self.assertEqual(alert.subject_child_id, assessment.subject_child_id)
        self.assertTrue(AlertEvidence.objects.filter(
            alert=alert, risk_assessment=assessment, moderation_signal__isnull=True
        ).exists())
        self.assertEqual(AlertRecipient.objects.count(), 0)

    def test_no_escalation_without_priority_creates_nothing(self):
        identifier = uuid.uuid4()
        with self.assertRaises(MessageBlockedError):
            self._send(BLOCKED_TEXT, identifier)
        decision = ModerationDecision.objects.get(client_message_id=identifier)
        signal = decision.signals.get(rule_code="THREAT_DIRECT_KILL_V1")
        _make_assessment(
            decision, normalize_moderation_signal(signal)[0],
            outcome=RiskOutcome.NO_ESCALATION,
        )
        result = materialize_alerts_for_decision(decision_id=decision.pk)
        self.assertEqual(result.created_alerts, 0)
        self.assertEqual(AlertEvidence.objects.count(), 0)

    def test_unrelated_escalated_child_rejects_all_writes(self):
        sent = self._send(PRIORITY_TEXT)
        decision = ModerationDecision.objects.get(message=sent.message)
        signal = decision.signals.first()
        perspective = normalize_moderation_signal(signal)[0]
        outsider = User.objects.create_child(alias="m7.mat.cc.outsider")
        # La evaluación es una fila válida en el esquema M6, pero no puede
        # atribuirse a un CHILD ajeno a la Conversation de esta Decision.
        altered = type("Perspective", (), {
            "subject_child_id": outsider.pk,
            "counterparty_id": perspective.counterparty_id,
            "perspective_role": perspective.perspective_role,
            "correlation_family": perspective.correlation_family,
        })()
        _make_assessment(decision, altered, outcome=RiskOutcome.ESCALATED)
        with self.assertRaises(AlertMaterializationStateError):
            materialize_alerts_for_decision(decision_id=decision.pk)
        self.assertFalse(Alert.objects.exists())
        self.assertFalse(AlertEvidence.objects.exists())

    def test_m5_materializes_without_snapshot_but_never_grants_access(self):
        with patch(
            "modules.messaging.services.try_capture_audience_for_new_decision",
            return_value=False,
        ):
            sent = self._send(PRIORITY_TEXT)
        decision = ModerationDecision.objects.get(message=sent.message)
        self.assertFalse(AlertAudienceCapture.objects.filter(
            moderation_decision=decision
        ).exists())
        self.assertGreater(
            materialize_alerts_for_decision(decision_id=decision.pk).created_alerts, 0
        )
        self.assertFalse(AlertRecipient.objects.exists())


class ChildAdultMaterializationTests(ChildAdultModerationFixtureMixin, TestCase):
    def setUp(self):
        self.create_fixture(prefix=f"m7.mat.ca.{uuid.uuid4().hex[:8]}")

    def _priority_decision(self):
        conversation = self.resolve_guardian_conversation()
        sent = self.send(conversation, sender=self.child, body=PRIORITY_TEXT)
        return ModerationDecision.objects.get(message=sent.message)

    def test_priority_m5_is_independent_of_m6(self):
        decision = self._priority_decision()
        result = materialize_alerts_for_decision(decision_id=decision.pk)
        self.assertEqual(result.created_alerts, 1)
        alert = Alert.objects.get()
        self.assertEqual(alert.subject_child_id, self.child.pk)
        self.assertEqual(AlertEvidence.objects.filter(alert=alert).count(), 1)
        self.assertFalse(RiskAssessment.objects.exists())

    def test_priority_survives_no_escalation_and_replay(self):
        decision = self._priority_decision()
        first = materialize_alerts_for_decision(decision_id=decision.pk)
        signal = decision.signals.get(protection_level=ProtectionLevel.PRIORITY_SIGNAL)
        _make_assessment(
            decision, normalize_moderation_signal(signal)[0],
            outcome=RiskOutcome.NO_ESCALATION,
        )
        second = materialize_alerts_for_decision(decision_id=decision.pk)
        self.assertEqual(first.alert_ids, second.alert_ids)
        self.assertEqual(second.created_alerts, 0)
        self.assertEqual(second.created_evidence, 0)
        self.assertEqual(Alert.objects.count(), 1)
        self.assertEqual(AlertEvidence.objects.count(), 1)

    def test_evidence_error_rolls_back_new_alert_and_previous_links(self):
        decision = self._priority_decision()
        signal = decision.signals.get(protection_level=ProtectionLevel.PRIORITY_SIGNAL)
        _make_assessment(
            decision, normalize_moderation_signal(signal)[0],
            outcome=RiskOutcome.ESCALATED,
        )
        original_get_or_create = AlertEvidence.objects.get_or_create
        attempts = [0]

        def fail_second_evidence(*args, **kwargs):
            attempts[0] += 1
            if attempts[0] == 2:
                raise RuntimeError("fallo sintético al persistir segunda evidencia")
            return original_get_or_create(*args, **kwargs)

        with patch.object(
            AlertEvidence.objects, "get_or_create", side_effect=fail_second_evidence
        ):
            with self.assertRaises(RuntimeError):
                materialize_alerts_for_decision(decision_id=decision.pk)
        self.assertEqual(attempts[0], 2)
        self.assertFalse(Alert.objects.exists())
        self.assertFalse(AlertEvidence.objects.exists())

    def test_escalated_m6_enriches_same_m5_alert_without_duplicate(self):
        decision = self._priority_decision()
        first = materialize_alerts_for_decision(decision_id=decision.pk)
        signal = decision.signals.get(protection_level=ProtectionLevel.PRIORITY_SIGNAL)
        assessment = _make_assessment(
            decision, normalize_moderation_signal(signal)[0],
            outcome=RiskOutcome.ESCALATED,
        )
        second = materialize_alerts_for_decision(decision_id=decision.pk)
        third = materialize_alerts_for_decision(decision_id=decision.pk)
        self.assertEqual(first.alert_ids, second.alert_ids)
        self.assertEqual(second.alert_ids, third.alert_ids)
        self.assertEqual(second.created_alerts, 0)
        self.assertEqual(second.created_evidence, 1)
        self.assertEqual(third.created_evidence, 0)
        alert = Alert.objects.get()
        self.assertEqual(alert.subject_child_id, self.child.pk)
        self.assertEqual(AlertEvidence.objects.filter(alert=alert).count(), 2)
        self.assertTrue(AlertEvidence.objects.filter(risk_assessment=assessment).exists())
        self.assertEqual(AlertRecipient.objects.count(), 0)
