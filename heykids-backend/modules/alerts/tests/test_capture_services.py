"""Pruebas dirigidas al snapshot de tutela sin modificar Messaging."""

import uuid
from unittest.mock import patch

from django.db import IntegrityError
from django.test import TestCase
from django.utils import timezone

from modules.accounts.models import User
from modules.alerts.capture_integration import try_capture_audience_for_new_decision
from modules.alerts.capture_services import (
    AudienceCaptureStateError,
    capture_audience_for_new_decision,
)
from modules.alerts.models import AlertAudienceAtEvent, AlertAudienceCapture
from modules.contacts.models import ContactPair
from modules.families.models import (
    Family, FamilyMembership, GuardianRelationship, GuardianRole,
    RelationshipStatus,
)
from modules.messaging.adult_conversation_services import resolve_child_adult_conversation
from modules.messaging.models import Conversation, ConversationType
from modules.moderation.enums import (
    DeliveryDecision, ModerationCategory, PolicyScope, ProtectionLevel,
)
from modules.moderation.models import ModerationDecision, ModerationSignal


class AudienceCaptureTests(TestCase):
    def setUp(self):
        self.adult = User.objects.create_adult(
            email="m7.capture.adult@example.com", alias="m7.capture.adult",
            password="M7CapturePassword-2026!",
        )
        self.child = User.objects.create_child(alias="m7.capture.child")
        self.family = Family.objects.create(
            name="M7 Capture Family", created_by=self.adult,
        )
        for member in (self.adult, self.child):
            FamilyMembership.objects.create(family=self.family, user=member)
        self.relationship = GuardianRelationship.objects.create(
            family=self.family, guardian=self.adult, child=self.child,
            role=GuardianRole.PRIMARY, created_by=self.adult,
        )
        self.conversation = resolve_child_adult_conversation(
            child=self.child, adult_id=self.adult.pk,
        ).conversation

    def _decision(self, *, conversation=None, sender=None, scope=None,
                  delivery=DeliveryDecision.BLOCK, with_signal=True):
        decision = ModerationDecision.objects.create(
            conversation=conversation or self.conversation,
            sender=sender or self.adult,
            client_message_id=uuid.uuid4(),
            policy_scope=scope or PolicyScope.GUARDIAN_TO_CHILD,
            delivery_decision=delivery,
            protection_level=ProtectionLevel.ORDINARY_SIGNAL if with_signal else ProtectionLevel.NONE,
            policy_version="m7-capture-test-v1",
            body_fingerprint=bytes(32),
            fingerprint_key_version="m7-capture-test-key-v1",
            message=None,
        )
        if with_signal:
            ModerationSignal.objects.create(
                decision=decision,
                category=ModerationCategory.THREATS_AND_INTIMIDATION,
                rule_code="THREAT_DIRECT_KILL_V1",
                delivery_effect=DeliveryDecision.BLOCK,
                protection_level=ProtectionLevel.ORDINARY_SIGNAL,
            )
        return decision

    def test_single_guardian_captured_for_blocked_event(self):
        decision = self._decision()
        ids = capture_audience_for_new_decision(decision_id=decision.pk)
        self.assertEqual(len(ids), 1)
        capture = AlertAudienceCapture.objects.get(moderation_decision=decision)
        self.assertEqual(capture.subject_child_id, self.child.pk)
        self.assertEqual(capture.family_id, self.family.pk)
        self.assertIsNotNone(capture.completed_at)
        candidate = capture.candidates.get()
        self.assertEqual(candidate.guardian_id, self.adult.pk)
        self.assertEqual(candidate.guardian_relationship_id, self.relationship.pk)

    def test_new_guardian_does_not_appear_in_historical_snapshot(self):
        decision = self._decision()
        original = capture_audience_for_new_decision(decision_id=decision.pk)
        newcomer = User.objects.create_adult(
            email="m7.capture.new@example.com", alias="m7.capture.new",
            password="M7CapturePassword-2026!",
        )
        FamilyMembership.objects.create(family=self.family, user=newcomer)
        GuardianRelationship.objects.create(
            family=self.family, guardian=newcomer, child=self.child,
            role=GuardianRole.SECONDARY, created_by=self.adult,
        )
        replay = capture_audience_for_new_decision(decision_id=decision.pk)
        self.assertEqual(set(original), set(replay))
        self.assertEqual(
            set(AlertAudienceAtEvent.objects.filter(
                capture__moderation_decision=decision,
            ).values_list("guardian_id", flat=True)),
            {self.adult.pk},
        )

    def test_snapshot_is_complete_with_zero_candidates(self):
        GuardianRelationship.objects.filter(pk=self.relationship.pk).update(
            status=RelationshipStatus.REVOKED,
            revoked_by=self.adult,
            revoked_at=timezone.now(),
        )
        decision = self._decision()
        capture_audience_for_new_decision(decision_id=decision.pk)
        capture = AlertAudienceCapture.objects.get(moderation_decision=decision)
        self.assertEqual(capture.family_id, self.family.pk)
        self.assertFalse(capture.candidates.exists())

    def test_two_existing_guardians_are_recorded_as_candidates(self):
        second_guardian = User.objects.create_adult(
            email="m7.capture.second.adult@example.com",
            alias="m7.capture.second.adult",
            password="M7CapturePassword-2026!",
        )
        FamilyMembership.objects.create(family=self.family, user=second_guardian)
        GuardianRelationship.objects.create(
            family=self.family, guardian=second_guardian, child=self.child,
            role=GuardianRole.SECONDARY, created_by=self.adult,
        )
        decision = self._decision()
        capture_audience_for_new_decision(decision_id=decision.pk)
        capture = AlertAudienceCapture.objects.get(moderation_decision=decision)
        self.assertEqual(
            set(capture.candidates.values_list("guardian_id", flat=True)),
            {self.adult.pk, second_guardian.pk},
        )

    def test_both_children_get_separate_snapshots(self):
        second = User.objects.create_child(alias="m7.capture.second")
        child_a, child_b = sorted((self.child, second), key=lambda child: child.pk)
        pair = ContactPair.objects.create(child_a=child_a, child_b=child_b)
        conversation = Conversation.objects.create(
            conversation_type=ConversationType.CHILD_CHILD,
            pair=pair,
        )
        decision = self._decision(
            conversation=conversation,
            sender=self.child,
            scope=PolicyScope.CHILD_TO_CHILD,
        )
        capture_audience_for_new_decision(decision_id=decision.pk)
        captures = AlertAudienceCapture.objects.filter(moderation_decision=decision)
        self.assertEqual(captures.count(), 2)
        self.assertEqual(
            set(captures.values_list("subject_child_id", flat=True)),
            {self.child.pk, second.pk},
        )
        self.assertEqual(captures.get(subject_child=second).candidates.count(), 0)

    def test_partial_existing_snapshot_must_not_be_completed_later(self):
        second = User.objects.create_child(alias="m7.capture.partial")
        child_a, child_b = sorted((self.child, second), key=lambda child: child.pk)
        pair = ContactPair.objects.create(child_a=child_a, child_b=child_b)
        conversation = Conversation.objects.create(
            conversation_type=ConversationType.CHILD_CHILD,
            pair=pair,
        )
        decision = self._decision(
            conversation=conversation,
            sender=self.child,
            scope=PolicyScope.CHILD_TO_CHILD,
        )
        AlertAudienceCapture.objects.create(
            moderation_decision=decision,
            subject_child=self.child,
            family=self.family,
        )
        with self.assertRaises(AudienceCaptureStateError):
            capture_audience_for_new_decision(decision_id=decision.pk)
        self.assertEqual(AlertAudienceCapture.objects.filter(
            moderation_decision=decision,
        ).count(), 1)

    def test_incomplete_single_child_snapshot_cannot_be_replayed_as_complete(self):
        decision = self._decision()
        incomplete = AlertAudienceCapture.objects.create(
            moderation_decision=decision,
            subject_child=self.child,
            family=self.family,
        )
        self.assertIsNone(incomplete.completed_at)
        with self.assertRaises(AudienceCaptureStateError):
            capture_audience_for_new_decision(decision_id=decision.pk)
        incomplete.refresh_from_db()
        self.assertIsNone(incomplete.completed_at)
        self.assertFalse(incomplete.candidates.exists())

    def test_failure_rolls_back_capture_but_preserves_m5_decision(self):
        decision = self._decision()
        with patch(
            "modules.alerts.capture_services.AlertAudienceAtEvent.objects.bulk_create",
            side_effect=IntegrityError("fallo-sintetico"),
        ):
            self.assertFalse(try_capture_audience_for_new_decision(
                decision_id=decision.pk,
            ))
        self.assertFalse(AlertAudienceCapture.objects.filter(
            moderation_decision=decision,
        ).exists())
        self.assertTrue(ModerationDecision.objects.filter(pk=decision.pk).exists())
