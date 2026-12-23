from dataclasses import replace
from datetime import datetime, timedelta, timezone
from uuid import UUID

from django.test import SimpleTestCase

from modules.moderation.enums import (
    ModerationCategory,
    PolicyScope,
    ProtectionLevel,
)
from modules.risk.dto import RiskPerspective
from modules.risk.enums import (
    RiskCorrelationFamily,
    RiskOutcome,
    RiskPerspectiveRole,
)
from modules.risk.exceptions import (
    RiskPolicyCompatibilityError,
    RiskValidationError,
)
from modules.risk.policy import (
    DIRECT_KILL_SINGLE_EVENT,
    DIRECT_PHYSICAL_REPEAT_24H,
    DIRECT_PHYSICAL_REPEAT_7D,
    M5_PRIORITY_DIRECT_PATH,
    NO_ESCALATION,
    PERSONAL_INFORMATION_REPEAT_24H,
    PERSONAL_INFORMATION_REPEAT_7D,
    SEXUAL_IMAGE_REQUEST_SINGLE_EVENT,
    VERBAL_AGGRESSION_SINGLE_EVENT,
    _Window,
    _window_is_better,
    evaluate_risk_group,
)


class RiskPolicyTests(SimpleTestCase):
    BASE_TIME = datetime(
        2026,
        1,
        1,
        12,
        0,
        tzinfo=timezone.utc,
    )

    SUBJECT_ID = UUID(int=1000)
    COUNTERPARTY_ID = UUID(int=2000)

    def _category_for_rule(self, rule_code):
        if rule_code == "VERBAL_AGGRESSION_LEXICON_V1":
            return ModerationCategory.VERBAL_AGGRESSION

        if rule_code in {
            "THREAT_DIRECT_KILL_V1",
            "THREAT_DIRECT_PHYSICAL_V1",
        }:
            return ModerationCategory.THREATS_AND_INTIMIDATION

        if rule_code in {
            "SEXUAL_IMAGE_REQUEST_V1",
            "SEXUAL_REQUEST_RECEIVED_V1",
        }:
            return ModerationCategory.SEXUAL_CONTENT

        if rule_code.startswith("PERSONAL_"):
            return ModerationCategory.PERSONAL_INFORMATION

        return ModerationCategory.CHILD_VULNERABILITY

    def _perspective(
        self,
        *,
        decision_int,
        signal_int,
        offset=timedelta(0),
        rule_code="THREAT_DIRECT_PHYSICAL_V1",
        role=RiskPerspectiveRole.ACTOR,
        family=RiskCorrelationFamily.DIRECT_THREAT,
        subject_id=None,
        counterparty_id=None,
    ):
        protection = (
            ProtectionLevel.PRIORITY_SIGNAL
            if role == RiskPerspectiveRole.SELF_REPORTED
            else ProtectionLevel.ORDINARY_SIGNAL
        )

        subject = subject_id or self.SUBJECT_ID
        counterparty = counterparty_id or self.COUNTERPARTY_ID

        return RiskPerspective(
            source_signal_id=UUID(int=signal_int),
            source_decision_id=UUID(int=decision_int),
            subject_child_id=subject,
            message_sender_id=subject,
            counterparty_id=counterparty,
            perspective_role=role,
            correlation_family=family,
            policy_scope=PolicyScope.CHILD_TO_CHILD,
            category=self._category_for_rule(rule_code),
            rule_code=rule_code,
            protection_level=protection,
            occurred_at=self.BASE_TIME + offset,
        )

    def _decision_ids(self, evaluation):
        return tuple(
            dict.fromkeys(
                perspective.source_decision_id
                for perspective in evaluation.selected_evidence
            )
        )

    def test_direct_kill_escalates_single_event(self):
        trigger = self._perspective(
            decision_int=1,
            signal_int=101,
            rule_code="THREAT_DIRECT_KILL_V1",
        )

        result = evaluate_risk_group(
            trigger_decision_id=trigger.source_decision_id,
            perspectives=(trigger,),
        )

        self.assertEqual(result.outcome, RiskOutcome.ESCALATED)
        self.assertEqual(
            result.assessment_rule_code,
            DIRECT_KILL_SINGLE_EVENT,
        )
        self.assertEqual(result.window_start, trigger.occurred_at)
        self.assertEqual(result.window_end, trigger.occurred_at)
        self.assertEqual(result.selected_evidence, (trigger,))

    def test_sexual_image_request_escalates_single_event(self):
        trigger = self._perspective(
            decision_int=2,
            signal_int=102,
            rule_code="SEXUAL_IMAGE_REQUEST_V1",
            family=RiskCorrelationFamily.SEXUAL_REQUEST,
        )

        result = evaluate_risk_group(
            trigger_decision_id=trigger.source_decision_id,
            perspectives=(trigger,),
        )

        self.assertEqual(result.outcome, RiskOutcome.ESCALATED)
        self.assertEqual(
            result.assessment_rule_code,
            SEXUAL_IMAGE_REQUEST_SINGLE_EVENT,
        )

    def test_offensive_lexicon_escalates_single_event_without_priority_signal(self):
        trigger = self._perspective(
            decision_int=40,
            signal_int=140,
            rule_code="VERBAL_AGGRESSION_LEXICON_V1",
            family=RiskCorrelationFamily.VERBAL_AGGRESSION,
        )
        result = evaluate_risk_group(
            trigger_decision_id=trigger.source_decision_id,
            perspectives=(trigger,),
        )
        self.assertEqual(trigger.protection_level, ProtectionLevel.ORDINARY_SIGNAL)
        self.assertEqual(result.outcome, RiskOutcome.ESCALATED)
        self.assertEqual(result.assessment_rule_code, VERBAL_AGGRESSION_SINGLE_EVENT)
        self.assertEqual(result.selected_evidence, (trigger,))

    def test_kill_has_precedence_over_physical_on_same_trigger(self):
        kill = self._perspective(
            decision_int=3,
            signal_int=103,
            rule_code="THREAT_DIRECT_KILL_V1",
        )
        physical = self._perspective(
            decision_int=3,
            signal_int=104,
            rule_code="THREAT_DIRECT_PHYSICAL_V1",
        )
        previous = self._perspective(
            decision_int=4,
            signal_int=105,
            offset=timedelta(hours=-1),
        )

        result = evaluate_risk_group(
            trigger_decision_id=kill.source_decision_id,
            perspectives=(
                previous,
                physical,
                kill,
            ),
        )

        self.assertEqual(result.outcome, RiskOutcome.ESCALATED)
        self.assertEqual(
            result.assessment_rule_code,
            DIRECT_KILL_SINGLE_EVENT,
        )
        self.assertEqual(
            set(result.selected_evidence),
            {kill, physical},
        )

    def test_physical_repeat_escalates_at_exactly_24_hours(self):
        previous = self._perspective(
            decision_int=10,
            signal_int=110,
            offset=timedelta(hours=-24),
        )
        trigger = self._perspective(
            decision_int=11,
            signal_int=111,
        )

        result = evaluate_risk_group(
            trigger_decision_id=trigger.source_decision_id,
            perspectives=(trigger, previous),
        )

        self.assertEqual(result.outcome, RiskOutcome.ESCALATED)
        self.assertEqual(
            result.assessment_rule_code,
            DIRECT_PHYSICAL_REPEAT_24H,
        )
        self.assertEqual(
            set(self._decision_ids(result)),
            {
                previous.source_decision_id,
                trigger.source_decision_id,
            },
        )

    def test_two_physical_events_over_24h_do_not_short_escalate(self):
        previous = self._perspective(
            decision_int=12,
            signal_int=112,
            offset=timedelta(hours=-24, microseconds=-1),
        )
        trigger = self._perspective(
            decision_int=13,
            signal_int=113,
        )

        result = evaluate_risk_group(
            trigger_decision_id=trigger.source_decision_id,
            perspectives=(previous, trigger),
        )

        self.assertEqual(
            result.outcome,
            RiskOutcome.NO_ESCALATION,
        )
        self.assertEqual(
            result.assessment_rule_code,
            NO_ESCALATION,
        )
        self.assertEqual(len(self._decision_ids(result)), 2)

    def test_physical_repeat_escalates_at_exactly_7_days(self):
        oldest = self._perspective(
            decision_int=20,
            signal_int=120,
            offset=timedelta(days=-7),
        )
        middle = self._perspective(
            decision_int=21,
            signal_int=121,
            offset=timedelta(days=-3, hours=-12),
        )
        trigger = self._perspective(
            decision_int=22,
            signal_int=122,
        )

        result = evaluate_risk_group(
            trigger_decision_id=trigger.source_decision_id,
            perspectives=(middle, trigger, oldest),
        )

        self.assertEqual(result.outcome, RiskOutcome.ESCALATED)
        self.assertEqual(
            result.assessment_rule_code,
            DIRECT_PHYSICAL_REPEAT_7D,
        )
        self.assertEqual(len(self._decision_ids(result)), 3)

    def test_short_recurrence_has_precedence_over_seven_day_rule(self):
        older = self._perspective(
            decision_int=30,
            signal_int=130,
            offset=timedelta(days=-4),
        )
        recent = self._perspective(
            decision_int=31,
            signal_int=131,
            offset=timedelta(hours=-3),
        )
        trigger = self._perspective(
            decision_int=32,
            signal_int=132,
        )

        result = evaluate_risk_group(
            trigger_decision_id=trigger.source_decision_id,
            perspectives=(older, trigger, recent),
        )

        self.assertEqual(
            result.assessment_rule_code,
            DIRECT_PHYSICAL_REPEAT_24H,
        )
        self.assertEqual(
            set(self._decision_ids(result)),
            {
                recent.source_decision_id,
                trigger.source_decision_id,
            },
        )

    def test_recurrence_counts_distinct_decisions_not_signals(self):
        same_decision_a = self._perspective(
            decision_int=40,
            signal_int=140,
            offset=timedelta(hours=-1),
        )
        same_decision_b = self._perspective(
            decision_int=40,
            signal_int=141,
            offset=timedelta(hours=-1),
        )
        trigger = self._perspective(
            decision_int=41,
            signal_int=142,
        )

        result = evaluate_risk_group(
            trigger_decision_id=trigger.source_decision_id,
            perspectives=(
                same_decision_a,
                same_decision_b,
                trigger,
            ),
        )

        self.assertEqual(
            result.assessment_rule_code,
            DIRECT_PHYSICAL_REPEAT_24H,
        )
        self.assertEqual(len(self._decision_ids(result)), 2)
        self.assertEqual(len(result.selected_evidence), 3)

    def test_kill_only_history_does_not_count_as_physical_recurrence(self):
        historical_kill = self._perspective(
            decision_int=50,
            signal_int=150,
            offset=timedelta(hours=-1),
            rule_code="THREAT_DIRECT_KILL_V1",
        )
        trigger = self._perspective(
            decision_int=51,
            signal_int=151,
            rule_code="THREAT_DIRECT_PHYSICAL_V1",
        )

        result = evaluate_risk_group(
            trigger_decision_id=trigger.source_decision_id,
            perspectives=(historical_kill, trigger),
        )

        self.assertEqual(
            result.outcome,
            RiskOutcome.NO_ESCALATION,
        )
        self.assertEqual(
            result.assessment_rule_code,
            NO_ESCALATION,
        )
        self.assertEqual(
            result.selected_evidence,
            (trigger,),
        )

    def test_future_event_time_can_participate_in_trigger_window(self):
        trigger = self._perspective(
            decision_int=60,
            signal_int=160,
        )
        later = self._perspective(
            decision_int=61,
            signal_int=161,
            offset=timedelta(hours=2),
        )

        result = evaluate_risk_group(
            trigger_decision_id=trigger.source_decision_id,
            perspectives=(later, trigger),
        )

        self.assertEqual(result.outcome, RiskOutcome.ESCALATED)
        self.assertEqual(
            result.assessment_rule_code,
            DIRECT_PHYSICAL_REPEAT_24H,
        )
        self.assertEqual(result.window_end, later.occurred_at)

    def test_personal_involved_combines_email_phone_and_address(self):
        email = self._perspective(
            decision_int=70,
            signal_int=170,
            offset=timedelta(days=-6),
            rule_code="PERSONAL_EMAIL_EXPLICIT_V1",
            role=RiskPerspectiveRole.INVOLVED,
            family=RiskCorrelationFamily.PERSONAL_INFORMATION,
        )
        phone = self._perspective(
            decision_int=71,
            signal_int=171,
            offset=timedelta(days=-3),
            rule_code="PERSONAL_PHONE_EXPLICIT_V1",
            role=RiskPerspectiveRole.INVOLVED,
            family=RiskCorrelationFamily.PERSONAL_INFORMATION,
        )
        address = self._perspective(
            decision_int=72,
            signal_int=172,
            rule_code="PERSONAL_ADDRESS_EXPLICIT_V1",
            role=RiskPerspectiveRole.INVOLVED,
            family=RiskCorrelationFamily.PERSONAL_INFORMATION,
        )

        result = evaluate_risk_group(
            trigger_decision_id=address.source_decision_id,
            perspectives=(phone, address, email),
        )

        self.assertEqual(result.outcome, RiskOutcome.ESCALATED)
        self.assertEqual(
            result.assessment_rule_code,
            PERSONAL_INFORMATION_REPEAT_7D,
        )
        self.assertEqual(len(self._decision_ids(result)), 3)

    def test_personal_request_target_repeats_only_with_personal_request(self):
        previous = self._perspective(
            decision_int=80,
            signal_int=180,
            offset=timedelta(hours=-4),
            rule_code="PERSONAL_REQUEST_EXPLICIT_V1",
            role=RiskPerspectiveRole.TARGET,
            family=RiskCorrelationFamily.PERSONAL_INFORMATION,
        )
        trigger = self._perspective(
            decision_int=81,
            signal_int=181,
            rule_code="PERSONAL_REQUEST_EXPLICIT_V1",
            role=RiskPerspectiveRole.TARGET,
            family=RiskCorrelationFamily.PERSONAL_INFORMATION,
        )

        result = evaluate_risk_group(
            trigger_decision_id=trigger.source_decision_id,
            perspectives=(trigger, previous),
        )

        self.assertEqual(result.outcome, RiskOutcome.ESCALATED)
        self.assertEqual(
            result.assessment_rule_code,
            PERSONAL_INFORMATION_REPEAT_24H,
        )

    def test_self_reported_uses_m5_priority_direct_path(self):
        previous = self._perspective(
            decision_int=90,
            signal_int=190,
            offset=timedelta(hours=-1),
            rule_code="VULNERABILITY_SELF_HARM_V1",
            role=RiskPerspectiveRole.SELF_REPORTED,
            family=RiskCorrelationFamily.CHILD_VULNERABILITY,
        )
        trigger = self._perspective(
            decision_int=91,
            signal_int=191,
            rule_code="VULNERABILITY_SELF_HARM_V1",
            role=RiskPerspectiveRole.SELF_REPORTED,
            family=RiskCorrelationFamily.CHILD_VULNERABILITY,
        )

        result = evaluate_risk_group(
            trigger_decision_id=trigger.source_decision_id,
            perspectives=(previous, trigger),
        )

        self.assertEqual(
            result.outcome,
            RiskOutcome.NO_ESCALATION,
        )
        self.assertEqual(
            result.assessment_rule_code,
            M5_PRIORITY_DIRECT_PATH,
        )
        self.assertEqual(
            result.selected_evidence,
            (trigger,),
        )
        self.assertEqual(result.window_start, trigger.occurred_at)
        self.assertEqual(result.window_end, trigger.occurred_at)

    def test_no_escalation_persists_best_seven_day_candidate_window(self):
        previous = self._perspective(
            decision_int=100,
            signal_int=200,
            offset=timedelta(days=-5),
        )
        outside = self._perspective(
            decision_int=101,
            signal_int=201,
            offset=timedelta(days=-8),
        )
        trigger = self._perspective(
            decision_int=102,
            signal_int=202,
        )

        result = evaluate_risk_group(
            trigger_decision_id=trigger.source_decision_id,
            perspectives=(outside, trigger, previous),
        )

        self.assertEqual(
            result.assessment_rule_code,
            NO_ESCALATION,
        )
        self.assertEqual(
            set(self._decision_ids(result)),
            {
                previous.source_decision_id,
                trigger.source_decision_id,
            },
        )
        self.assertNotIn(
            outside.source_decision_id,
            self._decision_ids(result),
        )

    def test_best_window_prefers_shorter_span_after_maximizing_count(self):
        close_previous = self._perspective(
            decision_int=110,
            signal_int=210,
            offset=timedelta(hours=-5),
        )
        far_future = self._perspective(
            decision_int=111,
            signal_int=211,
            offset=timedelta(hours=20),
        )
        trigger = self._perspective(
            decision_int=112,
            signal_int=212,
        )

        result = evaluate_risk_group(
            trigger_decision_id=trigger.source_decision_id,
            perspectives=(far_future, trigger, close_previous),
        )

        self.assertEqual(
            set(self._decision_ids(result)),
            {
                close_previous.source_decision_id,
                trigger.source_decision_id,
            },
        )

    def test_best_window_prefers_most_recent_end_after_equal_span(self):
        previous = self._perspective(
            decision_int=120,
            signal_int=220,
            offset=timedelta(hours=-13),
        )
        future = self._perspective(
            decision_int=121,
            signal_int=221,
            offset=timedelta(hours=13),
        )
        trigger = self._perspective(
            decision_int=122,
            signal_int=222,
        )

        result = evaluate_risk_group(
            trigger_decision_id=trigger.source_decision_id,
            perspectives=(previous, trigger, future),
        )

        self.assertEqual(
            set(self._decision_ids(result)),
            {
                trigger.source_decision_id,
                future.source_decision_id,
            },
        )
        self.assertEqual(result.window_end, future.occurred_at)

    def test_uuid_sequence_is_final_window_tiebreaker(self):
        first = _Window(
            decision_ids=(
                UUID(int=1),
                UUID(int=10),
            ),
            window_start=self.BASE_TIME,
            window_end=self.BASE_TIME + timedelta(hours=1),
        )
        second = _Window(
            decision_ids=(
                UUID(int=2),
                UUID(int=10),
            ),
            window_start=self.BASE_TIME,
            window_end=self.BASE_TIME + timedelta(hours=1),
        )

        self.assertTrue(_window_is_better(first, second))
        self.assertFalse(_window_is_better(second, first))

    def test_input_order_does_not_change_evaluation(self):
        previous = self._perspective(
            decision_int=130,
            signal_int=230,
            offset=timedelta(hours=-2),
        )
        trigger = self._perspective(
            decision_int=131,
            signal_int=231,
        )

        forward = evaluate_risk_group(
            trigger_decision_id=trigger.source_decision_id,
            perspectives=(previous, trigger),
        )
        reversed_input = evaluate_risk_group(
            trigger_decision_id=trigger.source_decision_id,
            perspectives=(trigger, previous),
        )

        self.assertEqual(forward, reversed_input)

    def test_group_mismatch_is_rejected(self):
        trigger = self._perspective(
            decision_int=140,
            signal_int=240,
        )
        other_subject = replace(
            self._perspective(
                decision_int=141,
                signal_int=241,
                offset=timedelta(hours=-1),
            ),
            subject_child_id=UUID(int=9999),
        )

        with self.assertRaises(RiskValidationError):
            evaluate_risk_group(
                trigger_decision_id=trigger.source_decision_id,
                perspectives=(trigger, other_subject),
            )

    def test_missing_trigger_evidence_is_rejected(self):
        evidence = self._perspective(
            decision_int=150,
            signal_int=250,
        )

        with self.assertRaises(RiskValidationError):
            evaluate_risk_group(
                trigger_decision_id=UUID(int=999),
                perspectives=(evidence,),
            )

    def test_duplicate_source_signal_is_rejected(self):
        trigger = self._perspective(
            decision_int=160,
            signal_int=260,
        )
        duplicate_signal = replace(
            self._perspective(
                decision_int=161,
                signal_int=261,
                offset=timedelta(hours=-1),
            ),
            source_signal_id=trigger.source_signal_id,
        )

        with self.assertRaises(RiskValidationError):
            evaluate_risk_group(
                trigger_decision_id=trigger.source_decision_id,
                perspectives=(trigger, duplicate_signal),
            )

    def test_incompatible_role_family_is_rejected(self):
        trigger = self._perspective(
            decision_int=170,
            signal_int=270,
            rule_code="THREAT_DIRECT_PHYSICAL_V1",
            role=RiskPerspectiveRole.INVOLVED,
            family=RiskCorrelationFamily.DIRECT_THREAT,
        )

        with self.assertRaises(RiskPolicyCompatibilityError):
            evaluate_risk_group(
                trigger_decision_id=trigger.source_decision_id,
                perspectives=(trigger,),
            )

    def test_three_physical_events_over_seven_days_do_not_escalate(self):
        oldest = self._perspective(
            decision_int=180,
            signal_int=280,
            offset=timedelta(days=-7, microseconds=-1),
        )
        middle = self._perspective(
            decision_int=181,
            signal_int=281,
            offset=timedelta(days=-4),
        )
        trigger = self._perspective(
            decision_int=182,
            signal_int=282,
        )

        result = evaluate_risk_group(
            trigger_decision_id=trigger.source_decision_id,
            perspectives=(oldest, middle, trigger),
        )

        self.assertEqual(
            result.outcome,
            RiskOutcome.NO_ESCALATION,
        )
        self.assertEqual(
            result.assessment_rule_code,
            NO_ESCALATION,
        )
        self.assertEqual(
            set(self._decision_ids(result)),
            {
                middle.source_decision_id,
                trigger.source_decision_id,
            },
        )
