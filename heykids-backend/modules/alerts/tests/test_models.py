"""M7 schema checks on Django's disposable PostgreSQL test database."""

import uuid
from datetime import timedelta

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.test import TestCase
from django.utils import timezone

from modules.accounts.models import User
from modules.alerts.models import (
    Alert, AlertAudienceAtEvent, AlertAudienceCapture, AlertEvidence, AlertRecipient,
)
from modules.families.models import (
    Family, FamilyMembership, GuardianRelationship, GuardianRole,
)
from modules.messaging.adult_conversation_services import resolve_child_adult_conversation
from modules.moderation.enums import (
    DeliveryDecision, ModerationCategory, PolicyScope, ProtectionLevel,
)
from modules.moderation.models import ModerationDecision, ModerationSignal
from modules.risk.enums import RiskCorrelationFamily, RiskOutcome, RiskPerspectiveRole
from modules.risk.models import RiskAssessment


class AlertPersistenceTests(TestCase):
    def setUp(self):
        self.guardian = User.objects.create_adult(
            email="m7.schema.adult@example.com", alias="m7.schema.adult",
            password="M7SchemaPassword-2026!",
        )
        self.child = User.objects.create_child(alias="m7.schema.child")
        self.family = Family.objects.create(name="M7 Test Family", created_by=self.guardian)
        for person in (self.guardian, self.child):
            FamilyMembership.objects.create(family=self.family, user=person)
        self.guardian_relationship = GuardianRelationship.objects.create(
            family=self.family, guardian=self.guardian, child=self.child,
            role=GuardianRole.PRIMARY, created_by=self.guardian,
        )
        conversation = resolve_child_adult_conversation(
            child=self.child, adult_id=self.guardian.pk,
        ).conversation
        self.decision = ModerationDecision.objects.create(
            conversation=conversation,
            sender=self.guardian,
            client_message_id=uuid.uuid4(),
            policy_scope=PolicyScope.GUARDIAN_TO_CHILD,
            delivery_decision=DeliveryDecision.BLOCK,
            protection_level=ProtectionLevel.ORDINARY_SIGNAL,
            policy_version="m7-schema-test-v1",
            body_fingerprint=bytes(32),
            fingerprint_key_version="m7-schema-test-key-v1",
            message=None,
        )

    def _alert(self):
        return Alert.objects.create(
            trigger_decision=self.decision, subject_child=self.child,
        )

    def _capture(self):
        return AlertAudienceCapture.objects.create(
            moderation_decision=self.decision,
            subject_child=self.child,
            family=self.family,
        )

    def _signal(self):
        return ModerationSignal.objects.create(
            decision=self.decision,
            category=ModerationCategory.THREATS_AND_INTIMIDATION,
            rule_code="THREAT_DIRECT_KILL_V1",
            delivery_effect=DeliveryDecision.BLOCK,
            protection_level=ProtectionLevel.ORDINARY_SIGNAL,
        )

    def test_alert_is_unique_per_decision_and_child(self):
        self._alert()
        with self.assertRaises(IntegrityError), transaction.atomic():
            self._alert()
        self.assertEqual(Alert.objects.count(), 1)

    def test_capture_proves_completed_empty_snapshot_and_is_unique(self):
        capture = self._capture()
        self.assertEqual(capture.candidates.count(), 0)
        self.assertIsNone(capture.completed_at)
        # Una captura vacía puede completarse explícitamente.
        capture.completed_at = timezone.now()
        capture.save(update_fields=["completed_at"])
        self.assertIsNotNone(capture.completed_at)
        with self.assertRaises(IntegrityError), transaction.atomic():
            self._capture()
        self.assertEqual(AlertAudienceCapture.objects.count(), 1)

    def test_evidence_requires_exactly_one_source_and_is_unique(self):
        alert = self._alert()
        with self.assertRaises(IntegrityError), transaction.atomic():
            AlertEvidence.objects.create(alert=alert)
        signal = self._signal()
        now = timezone.now()
        assessment = RiskAssessment.objects.create(
            trigger_decision=self.decision,
            subject_child=self.child,
            counterparty=self.guardian,
            perspective_role=RiskPerspectiveRole.TARGET,
            correlation_family=RiskCorrelationFamily.DIRECT_THREAT,
            normalization_version="m7-schema-test-v1",
            policy_version="m7-schema-test-v1",
            outcome=RiskOutcome.ESCALATED,
            assessment_rule_code="m7-test-escalation",
            window_start=now - timedelta(minutes=1),
            window_end=now,
        )
        with self.assertRaises(IntegrityError), transaction.atomic():
            AlertEvidence.objects.create(
                alert=alert,
                moderation_signal=signal,
                risk_assessment=assessment,
            )
        AlertEvidence.objects.create(alert=alert, moderation_signal=signal)
        with self.assertRaises(IntegrityError), transaction.atomic():
            AlertEvidence.objects.create(alert=alert, moderation_signal=signal)
        self.assertEqual(alert.evidence_links.count(), 1)

    def test_historical_candidate_and_recipient_are_unique(self):
        alert = self._alert()
        capture = self._capture()
        candidate = AlertAudienceAtEvent.objects.create(
            capture=capture, guardian=self.guardian,
            guardian_relationship=self.guardian_relationship,
        )
        with self.assertRaises(IntegrityError), transaction.atomic():
            AlertAudienceAtEvent.objects.create(
                capture=capture, guardian=self.guardian,
                guardian_relationship=self.guardian_relationship,
            )
        AlertRecipient.objects.create(
            alert=alert, recipient=self.guardian, audience_candidate=candidate,
        )
        with self.assertRaises(IntegrityError), transaction.atomic():
            AlertRecipient.objects.create(
                alert=alert, recipient=self.guardian, audience_candidate=candidate,
            )
        self.assertEqual(alert.recipient_grants.count(), 1)

    def test_recipient_does_not_allow_mismatched_historical_subject(self):
        alert = self._alert()
        capture = self._capture()
        candidate = AlertAudienceAtEvent.objects.create(
            capture=capture, guardian=self.guardian,
            guardian_relationship=self.guardian_relationship,
        )
        other_child = User.objects.create_child(alias="m7.schema.otherchild")
        mismatched_alert = Alert(trigger_decision=self.decision, subject_child=other_child)
        # A mismatch between historical snapshot and alert is rejected even
        # when a foreign key to each table would be valid individually.
        mismatched_alert.save()
        grant = AlertRecipient(
            alert=mismatched_alert, recipient=self.guardian,
            audience_candidate=candidate,
        )
        with self.assertRaises(ValidationError):
            grant.full_clean()
        self.assertEqual(AlertRecipient.objects.count(), 0)

    def test_fingerprint_or_plaintext_is_not_duplicated_in_alert_tables(self):
        for model in (
            Alert, AlertEvidence, AlertAudienceCapture,
            AlertAudienceAtEvent, AlertRecipient,
        ):
            names = {field.name for field in model._meta.fields}
            self.assertTrue(names.isdisjoint({
                "body", "plaintext", "ciphertext", "body_fingerprint", "snippet",
            }))
