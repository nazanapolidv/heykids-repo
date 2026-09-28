import uuid
from datetime import timedelta

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models.deletion import ProtectedError
from django.test import TestCase

from modules.accounts.models import User
from modules.contacts.models import ContactPair
from modules.messaging.models import Conversation, ConversationType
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
    RiskCorrelationFamily,
    RiskOutcome,
    RiskPerspectiveRole,
)
from modules.risk.models import (
    RiskAssessment,
    RiskAssessmentEvidence,
    RiskEvidence,
)


class RiskModelTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.guardian = User.objects.create_adult(
            email="m6.model.guardian@example.com",
            alias="m6.model.guardian",
            password="SecurePassword123!",
        )
        cls.other_adult = User.objects.create_adult(
            email="m6.model.other@example.com",
            alias="m6.model.other",
            password="SecurePassword123!",
        )

        child_one = User.objects.create_child(
            alias="m6.model.child.one",
        )
        child_two = User.objects.create_child(
            alias="m6.model.child.two",
        )
        cls.outsider_child = User.objects.create_child(
            alias="m6.model.child.outsider",
        )

        ordered_children = sorted(
            (child_one, child_two),
            key=lambda user: user.id.int,
        )
        cls.child_a = ordered_children[0]
        cls.child_b = ordered_children[1]

        cls.pair = ContactPair.objects.create(
            child_a=cls.child_a,
            child_b=cls.child_b,
        )

        cls.child_adult_conversation = Conversation.objects.create(
            conversation_type=ConversationType.CHILD_ADULT,
            child=cls.child_a,
            adult=cls.guardian,
        )

        cls.child_child_conversation = Conversation.objects.create(
            conversation_type=ConversationType.CHILD_CHILD,
            pair=cls.pair,
        )

    def _create_decision(
        self,
        *,
        conversation=None,
        sender=None,
        policy_scope=PolicyScope.CHILD_TO_GUARDIAN,
    ):
        return ModerationDecision.objects.create(
            conversation=(
                conversation or self.child_adult_conversation
            ),
            sender=sender or self.child_a,
            client_message_id=uuid.uuid4(),
            policy_scope=policy_scope,
            delivery_decision=DeliveryDecision.BLOCK,
            protection_level=ProtectionLevel.ORDINARY_SIGNAL,
            policy_version="m5-v1",
            body_fingerprint=b"f" * 32,
            fingerprint_key_version="test-v1",
            message=None,
        )

    def _create_signal(
        self,
        decision,
        *,
        rule_code="THREAT_DIRECT_PHYSICAL_V1",
    ):
        return ModerationSignal.objects.create(
            decision=decision,
            category=ModerationCategory.THREATS_AND_INTIMIDATION,
            rule_code=rule_code,
            delivery_effect=DeliveryDecision.BLOCK,
            protection_level=ProtectionLevel.ORDINARY_SIGNAL,
        )

    def _build_evidence(
        self,
        signal,
        *,
        subject_child=None,
        counterparty=None,
        perspective_role=RiskPerspectiveRole.ACTOR,
        correlation_family=RiskCorrelationFamily.DIRECT_THREAT,
        **overrides,
    ):
        payload = {
            "source_signal": signal,
            "subject_child": subject_child or self.child_a,
            "counterparty": counterparty or self.guardian,
            "perspective_role": perspective_role,
            "correlation_family": correlation_family,
            "policy_scope": signal.decision.policy_scope,
            "category": signal.category,
            "rule_code": signal.rule_code,
            "protection_level": signal.protection_level,
            "normalization_version": RISK_NORMALIZATION_VERSION,
            "occurred_at": signal.decision.created_at,
        }
        payload.update(overrides)
        return RiskEvidence(**payload)

    def _build_assessment(
        self,
        decision,
        *,
        subject_child=None,
        counterparty=None,
        perspective_role=RiskPerspectiveRole.ACTOR,
        correlation_family=RiskCorrelationFamily.DIRECT_THREAT,
        **overrides,
    ):
        payload = {
            "trigger_decision": decision,
            "subject_child": subject_child or self.child_a,
            "counterparty": counterparty or self.guardian,
            "perspective_role": perspective_role,
            "correlation_family": correlation_family,
            "normalization_version": RISK_NORMALIZATION_VERSION,
            "policy_version": RISK_POLICY_VERSION,
            "outcome": RiskOutcome.NO_ESCALATION,
            "assessment_rule_code": "NO_ESCALATION_V1",
            "window_start": decision.created_at,
            "window_end": decision.created_at,
        }
        payload.update(overrides)
        return RiskAssessment(**payload)

    def test_valid_child_adult_persistence_and_link(self):
        decision = self._create_decision()
        signal = self._create_signal(decision)

        evidence = self._build_evidence(signal)
        evidence.full_clean()
        evidence.save()

        assessment = self._build_assessment(decision)
        assessment.full_clean()
        assessment.save()

        link = RiskAssessmentEvidence(
            assessment=assessment,
            evidence=evidence,
        )
        link.full_clean()
        link.save()

        self.assertEqual(evidence.source_signal_id, signal.id)
        self.assertEqual(
            assessment.trigger_decision_id,
            decision.id,
        )
        self.assertEqual(link.assessment_id, assessment.id)
        self.assertEqual(link.evidence_id, evidence.id)

    def test_child_child_participants_are_valid(self):
        decision = self._create_decision(
            conversation=self.child_child_conversation,
            sender=self.child_a,
            policy_scope=PolicyScope.CHILD_TO_CHILD,
        )
        signal = self._create_signal(decision)

        actor = self._build_evidence(
            signal,
            subject_child=self.child_a,
            counterparty=self.child_b,
            perspective_role=RiskPerspectiveRole.ACTOR,
        )
        actor.full_clean()
        actor.save()

        target = self._build_evidence(
            signal,
            subject_child=self.child_b,
            counterparty=self.child_a,
            perspective_role=RiskPerspectiveRole.TARGET,
        )
        target.full_clean()
        target.save()

        self.assertNotEqual(actor.subject_child_id, target.subject_child_id)
        self.assertEqual(actor.counterparty_id, target.subject_child_id)
        self.assertEqual(target.counterparty_id, actor.subject_child_id)

    def test_evidence_rejects_non_child_subject(self):
        decision = self._create_decision()
        signal = self._create_signal(decision)

        evidence = self._build_evidence(
            signal,
            subject_child=self.guardian,
            counterparty=self.child_a,
        )

        with self.assertRaises(ValidationError) as raised:
            evidence.full_clean()

        self.assertIn(
            "subject_child",
            raised.exception.message_dict,
        )

    def test_evidence_rejects_conversation_counterparty_mismatch(self):
        decision = self._create_decision()
        signal = self._create_signal(decision)

        evidence = self._build_evidence(
            signal,
            counterparty=self.other_adult,
        )

        with self.assertRaises(ValidationError) as raised:
            evidence.full_clean()

        self.assertIn(
            "counterparty",
            raised.exception.message_dict,
        )

    def test_child_child_evidence_rejects_outsider(self):
        decision = self._create_decision(
            conversation=self.child_child_conversation,
            sender=self.child_a,
            policy_scope=PolicyScope.CHILD_TO_CHILD,
        )
        signal = self._create_signal(decision)

        evidence = self._build_evidence(
            signal,
            subject_child=self.child_a,
            counterparty=self.outsider_child,
        )

        with self.assertRaises(ValidationError) as raised:
            evidence.full_clean()

        self.assertIn(
            "counterparty",
            raised.exception.message_dict,
        )

    def test_evidence_rejects_snapshot_mismatch(self):
        decision = self._create_decision()
        signal = self._create_signal(decision)

        evidence = self._build_evidence(
            signal,
            rule_code="OTHER_RULE_V1",
        )

        with self.assertRaises(ValidationError) as raised:
            evidence.full_clean()

        self.assertIn(
            "rule_code",
            raised.exception.message_dict,
        )

    def test_evidence_rejects_event_time_mismatch(self):
        decision = self._create_decision()
        signal = self._create_signal(decision)

        evidence = self._build_evidence(
            signal,
            occurred_at=(
                decision.created_at + timedelta(seconds=1)
            ),
        )

        with self.assertRaises(ValidationError) as raised:
            evidence.full_clean()

        self.assertIn(
            "occurred_at",
            raised.exception.message_dict,
        )

    def test_assessment_rejects_conversation_participant_mismatch(self):
        decision = self._create_decision()

        assessment = self._build_assessment(
            decision,
            counterparty=self.other_adult,
        )

        with self.assertRaises(ValidationError) as raised:
            assessment.full_clean()

        self.assertIn(
            "counterparty",
            raised.exception.message_dict,
        )

    def test_assessment_evidence_requires_compatible_role(self):
        decision = self._create_decision()
        signal = self._create_signal(decision)

        evidence = self._build_evidence(
            signal,
            perspective_role=RiskPerspectiveRole.TARGET,
        )
        evidence.full_clean()
        evidence.save()

        assessment = self._build_assessment(
            decision,
            perspective_role=RiskPerspectiveRole.ACTOR,
        )
        assessment.full_clean()
        assessment.save()

        link = RiskAssessmentEvidence(
            assessment=assessment,
            evidence=evidence,
        )

        with self.assertRaises(ValidationError) as raised:
            link.full_clean()

        self.assertIn(
            "evidence",
            raised.exception.message_dict,
        )

    def test_evidence_logical_identity_is_unique(self):
        decision = self._create_decision()
        signal = self._create_signal(decision)

        evidence = self._build_evidence(signal)
        evidence.save()

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                self._build_evidence(signal).save()

    def test_assessment_logical_identity_is_unique(self):
        decision = self._create_decision()

        assessment = self._build_assessment(decision)
        assessment.save()

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                self._build_assessment(decision).save()

    def test_assessment_evidence_link_is_unique(self):
        decision = self._create_decision()
        signal = self._create_signal(decision)

        evidence = self._build_evidence(signal)
        evidence.save()

        assessment = self._build_assessment(decision)
        assessment.save()

        RiskAssessmentEvidence.objects.create(
            assessment=assessment,
            evidence=evidence,
        )

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                RiskAssessmentEvidence.objects.create(
                    assessment=assessment,
                    evidence=evidence,
                )

    def test_database_rejects_same_subject_and_counterparty(self):
        decision = self._create_decision()
        signal = self._create_signal(decision)

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                RiskEvidence.objects.create(
                    source_signal=signal,
                    subject_child=self.child_a,
                    counterparty=self.child_a,
                    perspective_role=RiskPerspectiveRole.ACTOR,
                    correlation_family=(
                        RiskCorrelationFamily.DIRECT_THREAT
                    ),
                    policy_scope=decision.policy_scope,
                    category=signal.category,
                    rule_code=signal.rule_code,
                    protection_level=signal.protection_level,
                    normalization_version=(
                        RISK_NORMALIZATION_VERSION
                    ),
                    occurred_at=decision.created_at,
                )

    def test_database_rejects_inverted_assessment_window(self):
        decision = self._create_decision()

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                RiskAssessment.objects.create(
                    trigger_decision=decision,
                    subject_child=self.child_a,
                    counterparty=self.guardian,
                    perspective_role=RiskPerspectiveRole.ACTOR,
                    correlation_family=(
                        RiskCorrelationFamily.DIRECT_THREAT
                    ),
                    normalization_version=(
                        RISK_NORMALIZATION_VERSION
                    ),
                    policy_version=RISK_POLICY_VERSION,
                    outcome=RiskOutcome.NO_ESCALATION,
                    assessment_rule_code="NO_ESCALATION_V1",
                    window_start=(
                        decision.created_at + timedelta(seconds=1)
                    ),
                    window_end=decision.created_at,
                )

    def test_risk_relations_are_protected(self):
        decision = self._create_decision()
        signal = self._create_signal(decision)

        evidence = self._build_evidence(signal)
        evidence.save()

        assessment = self._build_assessment(decision)
        assessment.save()

        RiskAssessmentEvidence.objects.create(
            assessment=assessment,
            evidence=evidence,
        )

        with self.assertRaises(ProtectedError):
            signal.delete()

        with self.assertRaises(ProtectedError):
            evidence.delete()

        with self.assertRaises(ProtectedError):
            assessment.delete()

    def test_risk_models_do_not_define_sensitive_content_fields(self):
        forbidden = {
            "body",
            "plaintext",
            "ciphertext",
            "snippet",
            "phone",
            "email",
            "address",
            "password",
            "pin",
            "secret",
        }

        for model in (
            RiskEvidence,
            RiskAssessment,
            RiskAssessmentEvidence,
        ):
            field_names = {
                field.name.lower()
                for field in model._meta.get_fields()
            }

            self.assertTrue(
                field_names.isdisjoint(forbidden),
                msg=f"{model.__name__}: {field_names & forbidden}",
            )
