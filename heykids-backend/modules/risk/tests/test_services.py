import uuid
from datetime import timedelta
from unittest.mock import patch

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
from modules.risk import (
    RISK_NORMALIZATION_VERSION,
    RISK_POLICY_VERSION,
)
from modules.risk.enums import (
    RiskOutcome,
)
from modules.risk.exceptions import (
    RiskIdempotencyConflictError,
    RiskStateError,
    RiskValidationError,
)
from modules.risk.models import (
    RiskAssessment,
    RiskAssessmentEvidence,
    RiskEvidence,
)
from modules.risk.normalization import (
    normalize_moderation_signal,
)
from modules.risk.policy import (
    DIRECT_PHYSICAL_REPEAT_24H,
    NO_ESCALATION,
)
from modules.risk import services as risk_services
from modules.risk.services import (
    RiskProcessingResult,
    process_moderation_decision,
)


class RiskServicesTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        child_one = User.objects.create_child(
            alias="m6.service.child.one",
        )
        child_two = User.objects.create_child(
            alias="m6.service.child.two",
        )

        ordered = sorted(
            (child_one, child_two),
            key=lambda user: user.id.int,
        )

        cls.child_a = ordered[0]
        cls.child_b = ordered[1]

        cls.guardian = User.objects.create_adult(
            email="m6.service.guardian@example.com",
            alias="m6.service.guardian",
            password="SecurePassword123!",
        )

        cls.pair = ContactPair.objects.create(
            child_a=cls.child_a,
            child_b=cls.child_b,
        )

        cls.child_child_conversation = (
            Conversation.objects.create(
                conversation_type=(
                    ConversationType.CHILD_CHILD
                ),
                pair=cls.pair,
            )
        )

        cls.child_adult_conversation = (
            Conversation.objects.create(
                conversation_type=(
                    ConversationType.CHILD_ADULT
                ),
                child=cls.child_a,
                adult=cls.guardian,
            )
        )

    def _create_decision(
        self,
        *,
        sender=None,
        scope=PolicyScope.CHILD_TO_CHILD,
        conversation=None,
        created_at=None,
        protection_level=(
            ProtectionLevel.ORDINARY_SIGNAL
        ),
        delivery_decision=DeliveryDecision.BLOCK,
    ):
        decision = ModerationDecision.objects.create(
            conversation=(
                conversation
                or self.child_child_conversation
            ),
            sender=sender or self.child_a,
            client_message_id=uuid.uuid4(),
            policy_scope=scope,
            delivery_decision=delivery_decision,
            protection_level=protection_level,
            policy_version="m5-v1",
            body_fingerprint=b"s" * 32,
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
        category=(
            ModerationCategory.THREATS_AND_INTIMIDATION
        ),
        delivery_effect=DeliveryDecision.BLOCK,
        protection_level=(
            ProtectionLevel.ORDINARY_SIGNAL
        ),
    ):
        return ModerationSignal.objects.create(
            decision=decision,
            category=category,
            rule_code=rule_code,
            delivery_effect=delivery_effect,
            protection_level=protection_level,
        )

    def _physical_decision(
        self,
        *,
        created_at=None,
        sender=None,
    ):
        decision = self._create_decision(
            sender=sender,
            created_at=created_at,
        )

        self._create_signal(
            decision=decision,
        )

        return decision

    def _persist_evidence(
        self,
        perspective,
    ):
        evidence = RiskEvidence(
            source_signal_id=(
                perspective.source_signal_id
            ),
            subject_child_id=(
                perspective.subject_child_id
            ),
            counterparty_id=(
                perspective.counterparty_id
            ),
            perspective_role=(
                perspective.perspective_role.value
            ),
            correlation_family=(
                perspective.correlation_family.value
            ),
            policy_scope=(
                perspective.policy_scope.value
            ),
            category=perspective.category.value,
            rule_code=perspective.rule_code,
            protection_level=(
                perspective.protection_level.value
            ),
            normalization_version=(
                RISK_NORMALIZATION_VERSION
            ),
            occurred_at=perspective.occurred_at,
        )

        evidence.full_clean()
        evidence.save()

        return evidence

    def _manual_assessment(
        self,
        *,
        decision,
        perspective,
        evidence,
    ):
        assessment = RiskAssessment(
            trigger_decision=decision,
            subject_child_id=(
                perspective.subject_child_id
            ),
            counterparty_id=(
                perspective.counterparty_id
            ),
            perspective_role=(
                perspective.perspective_role.value
            ),
            correlation_family=(
                perspective.correlation_family.value
            ),
            normalization_version=(
                RISK_NORMALIZATION_VERSION
            ),
            policy_version=RISK_POLICY_VERSION,
            outcome=RiskOutcome.NO_ESCALATION,
            assessment_rule_code=NO_ESCALATION,
            window_start=perspective.occurred_at,
            window_end=perspective.occurred_at,
        )

        assessment.full_clean()
        assessment.save()

        link = RiskAssessmentEvidence(
            assessment=assessment,
            evidence=evidence,
        )
        link.full_clean()
        link.save()

        return assessment

    def test_invalid_decision_id_is_rejected(self):
        with self.assertRaises(RiskValidationError):
            process_moderation_decision(
                "not-a-uuid"
            )

    def test_missing_decision_is_rejected(self):
        with self.assertRaises(RiskStateError):
            process_moderation_decision(
                uuid.uuid4()
            )

    def test_decision_without_signals_requires_no_risk_work(self):
        decision = self._create_decision()

        result = process_moderation_decision(
            decision.id
        )

        self.assertIsInstance(
            result,
            RiskProcessingResult,
        )
        self.assertEqual(
            result.decision.id,
            decision.id,
        )
        self.assertEqual(
            result.assessments,
            (),
        )
        self.assertFalse(result.created)

        self.assertEqual(
            RiskEvidence.objects.count(),
            0,
        )
        self.assertEqual(
            RiskAssessment.objects.count(),
            0,
        )
        self.assertEqual(
            RiskAssessmentEvidence.objects.count(),
            0,
        )

    def test_first_processing_creates_all_child_child_groups(self):
        decision = self._physical_decision()

        result = process_moderation_decision(
            str(decision.id)
        )

        self.assertTrue(result.created)
        self.assertEqual(
            result.decision.id,
            decision.id,
        )

        self.assertEqual(
            len(result.assessments),
            2,
        )

        self.assertEqual(
            RiskAssessment.objects.count(),
            2,
        )
        self.assertEqual(
            RiskEvidence.objects.count(),
            2,
        )
        self.assertEqual(
            RiskAssessmentEvidence.objects.count(),
            2,
        )

        self.assertEqual(
            {
                assessment.assessment_rule_code
                for assessment in result.assessments
            },
            {
                NO_ESCALATION,
            },
        )

        self.assertEqual(
            {
                assessment.outcome
                for assessment in result.assessments
            },
            {
                RiskOutcome.NO_ESCALATION,
            },
        )

    def test_complete_replay_returns_existing_state(self):
        decision = self._physical_decision()

        first = process_moderation_decision(
            decision.id
        )

        counts_before = (
            RiskEvidence.objects.count(),
            RiskAssessment.objects.count(),
            RiskAssessmentEvidence.objects.count(),
        )

        second = process_moderation_decision(
            decision.id
        )

        counts_after = (
            RiskEvidence.objects.count(),
            RiskAssessment.objects.count(),
            RiskAssessmentEvidence.objects.count(),
        )

        self.assertTrue(first.created)
        self.assertFalse(second.created)

        self.assertEqual(
            tuple(
                assessment.id
                for assessment in first.assessments
            ),
            tuple(
                assessment.id
                for assessment in second.assessments
            ),
        )

        self.assertEqual(
            counts_before,
            counts_after,
        )

    def test_preexisting_evidence_without_assessment_is_reused(self):
        decision = self._physical_decision()
        signal = decision.signals.get()

        perspectives = normalize_moderation_signal(
            signal
        )

        preexisting = self._persist_evidence(
            perspectives[0]
        )

        self.assertEqual(
            RiskAssessment.objects.count(),
            0,
        )

        result = process_moderation_decision(
            decision.id
        )

        self.assertTrue(result.created)

        self.assertTrue(
            RiskEvidence.objects.filter(
                pk=preexisting.pk
            ).exists()
        )

        self.assertEqual(
            RiskEvidence.objects.count(),
            2,
        )
        self.assertEqual(
            RiskAssessment.objects.count(),
            2,
        )

    def test_recurrence_reads_committed_m5_without_prior_risk(self):
        now = timezone.now()

        previous = self._physical_decision(
            created_at=now - timedelta(hours=2)
        )
        trigger = self._physical_decision(
            created_at=now
        )

        self.assertFalse(
            RiskEvidence.objects.filter(
                source_signal__decision=previous
            ).exists()
        )

        result = process_moderation_decision(
            trigger.id
        )

        self.assertTrue(result.created)

        self.assertEqual(
            {
                assessment.assessment_rule_code
                for assessment in result.assessments
            },
            {
                DIRECT_PHYSICAL_REPEAT_24H,
            },
        )

        self.assertEqual(
            {
                assessment.outcome
                for assessment in result.assessments
            },
            {
                RiskOutcome.ESCALATED,
            },
        )

        self.assertEqual(
            RiskEvidence.objects.count(),
            4,
        )

        self.assertEqual(
            RiskAssessment.objects.count(),
            2,
        )

        self.assertEqual(
            RiskAssessmentEvidence.objects.count(),
            4,
        )

        self.assertTrue(
            RiskEvidence.objects.filter(
                source_signal__decision=previous
            ).exists()
        )

    def test_out_of_order_commit_preserves_observable_recurrence(
        self,
    ):
        now = timezone.now()

        # D2 ocurre después y es procesada primero.
        later = self._physical_decision(
            created_at=now,
        )

        first_result = process_moderation_decision(
            later.id
        )

        self.assertTrue(first_result.created)
        self.assertEqual(
            {
                assessment.assessment_rule_code
                for assessment in first_result.assessments
            },
            {
                NO_ESCALATION,
            },
        )

        # D1 aparece/commitea después, aunque su event-time
        # sea anterior. Al procesarla, D2 ya es durable y debe
        # poder formar parte de la ventana.
        earlier = self._physical_decision(
            created_at=now - timedelta(hours=2),
        )

        second_result = process_moderation_decision(
            earlier.id
        )

        self.assertTrue(second_result.created)

        self.assertEqual(
            {
                assessment.assessment_rule_code
                for assessment in second_result.assessments
            },
            {
                DIRECT_PHYSICAL_REPEAT_24H,
            },
        )
        self.assertEqual(
            {
                assessment.outcome
                for assessment in second_result.assessments
            },
            {
                RiskOutcome.ESCALATED,
            },
        )

    def test_different_counterparty_does_not_correlate(
        self,
    ):
        now = timezone.now()

        self._physical_decision(
            created_at=now - timedelta(hours=2),
        )

        child_c = User.objects.create_child(
            alias=f"m6.service.child.c.{uuid.uuid4().hex[:8]}",
        )

        ordered = sorted(
            (self.child_a, child_c),
            key=lambda user: user.id.int,
        )

        pair_ac = ContactPair.objects.create(
            child_a=ordered[0],
            child_b=ordered[1],
        )

        conversation_ac = Conversation.objects.create(
            conversation_type=(
                ConversationType.CHILD_CHILD
            ),
            pair=pair_ac,
        )

        trigger = self._create_decision(
            sender=self.child_a,
            conversation=conversation_ac,
            created_at=now,
        )
        self._create_signal(
            decision=trigger,
        )

        result = process_moderation_decision(
            trigger.id
        )

        self.assertTrue(result.created)
        self.assertEqual(
            {
                assessment.assessment_rule_code
                for assessment in result.assessments
            },
            {
                NO_ESCALATION,
            },
        )
        self.assertEqual(
            {
                assessment.outcome
                for assessment in result.assessments
            },
            {
                RiskOutcome.NO_ESCALATION,
            },
        )

    def test_different_perspective_roles_do_not_correlate(
        self,
    ):
        now = timezone.now()

        # A amenaza a B: A=ACTOR, B=TARGET.
        previous = self._physical_decision(
            sender=self.child_a,
            created_at=now - timedelta(hours=2),
        )

        # B amenaza a A: para los mismos participantes,
        # A=TARGET y B=ACTOR.
        trigger = self._physical_decision(
            sender=self.child_b,
            created_at=now,
        )

        self.assertNotEqual(
            previous.sender_id,
            trigger.sender_id,
        )

        result = process_moderation_decision(
            trigger.id
        )

        self.assertTrue(result.created)
        self.assertEqual(
            {
                assessment.assessment_rule_code
                for assessment in result.assessments
            },
            {
                NO_ESCALATION,
            },
        )
        self.assertEqual(
            {
                assessment.outcome
                for assessment in result.assessments
            },
            {
                RiskOutcome.NO_ESCALATION,
            },
        )

    def test_different_correlation_families_do_not_correlate(
        self,
    ):
        now = timezone.now()

        sexual = self._create_decision(
            sender=self.child_a,
            created_at=now - timedelta(hours=2),
        )
        self._create_signal(
            decision=sexual,
            rule_code="SEXUAL_IMAGE_REQUEST_V1",
            category=ModerationCategory.SEXUAL_CONTENT,
        )

        trigger = self._physical_decision(
            sender=self.child_a,
            created_at=now,
        )

        result = process_moderation_decision(
            trigger.id
        )

        self.assertTrue(result.created)

        # El evento sexual usa también normalización DIRECT,
        # pero pertenece a otra correlation_family. No puede
        # completar recurrencia de DIRECT_THREAT.
        self.assertEqual(
            {
                assessment.assessment_rule_code
                for assessment in result.assessments
            },
            {
                NO_ESCALATION,
            },
        )
        self.assertEqual(
            {
                assessment.outcome
                for assessment in result.assessments
            },
            {
                RiskOutcome.NO_ESCALATION,
            },
        )

    def test_partial_assessment_set_is_rejected(self):
        decision = self._physical_decision()
        signal = decision.signals.get()

        perspectives = normalize_moderation_signal(
            signal
        )

        perspective = perspectives[0]
        evidence = self._persist_evidence(
            perspective
        )

        self._manual_assessment(
            decision=decision,
            perspective=perspective,
            evidence=evidence,
        )

        self.assertEqual(
            RiskAssessment.objects.count(),
            1,
        )

        with self.assertRaises(RiskStateError):
            process_moderation_decision(
                decision.id
            )

        self.assertEqual(
            RiskAssessment.objects.count(),
            1,
        )

    def test_incomplete_assessment_links_are_rejected(self):
        decision = self._physical_decision()

        first = process_moderation_decision(
            decision.id
        )

        assessment = first.assessments[0]

        link = (
            assessment.evidence_links
            .order_by("id")
            .first()
        )

        link.delete()

        with self.assertRaises(RiskStateError):
            process_moderation_decision(
                decision.id
            )

    def test_persisted_assessment_conflict_is_rejected(self):
        decision = self._physical_decision()

        result = process_moderation_decision(
            decision.id
        )

        assessment = result.assessments[0]

        RiskAssessment.objects.filter(
            pk=assessment.pk
        ).update(
            assessment_rule_code="CORRUPT_RULE_V1"
        )

        with self.assertRaises(
            RiskIdempotencyConflictError
        ):
            process_moderation_decision(
                decision.id
            )

    def test_replay_does_not_rewrite_historical_snapshot(self):
        now = timezone.now()

        first_decision = self._physical_decision(
            created_at=now
        )

        first_result = process_moderation_decision(
            first_decision.id
        )

        self.assertEqual(
            {
                assessment.assessment_rule_code
                for assessment
                in first_result.assessments
            },
            {
                NO_ESCALATION,
            },
        )

        second_decision = self._physical_decision(
            created_at=now + timedelta(hours=1)
        )

        self.assertIsNotNone(second_decision.id)

        replay = process_moderation_decision(
            first_decision.id
        )

        self.assertFalse(replay.created)

        self.assertEqual(
            {
                assessment.assessment_rule_code
                for assessment in replay.assessments
            },
            {
                NO_ESCALATION,
            },
        )

        self.assertEqual(
            RiskAssessment.objects.filter(
                trigger_decision=first_decision
            ).count(),
            2,
        )

    def test_failure_rolls_back_entire_trigger_processing(self):
        decision = self._physical_decision()

        real_create = risk_services._create_assessment
        calls = 0

        def controlled_create(**kwargs):
            nonlocal calls
            calls += 1

            if calls == 2:
                raise RuntimeError(
                    "forced second assessment failure"
                )

            return real_create(**kwargs)

        with patch(
            "modules.risk.services._create_assessment",
            side_effect=controlled_create,
        ):
            with self.assertRaisesRegex(
                RuntimeError,
                "forced second assessment failure",
            ):
                process_moderation_decision(
                    decision.id
                )

        self.assertEqual(
            RiskEvidence.objects.count(),
            0,
        )
        self.assertEqual(
            RiskAssessment.objects.count(),
            0,
        )
        self.assertEqual(
            RiskAssessmentEvidence.objects.count(),
            0,
        )
