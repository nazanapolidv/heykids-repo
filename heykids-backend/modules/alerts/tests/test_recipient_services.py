"""M7.2: selección histórica y autorización vigente de destinatarios."""

import uuid

from django.test import TestCase
from django.utils import timezone

from modules.accounts.models import User
from modules.alerts.materialization_services import (
    materialize_alerts_for_decision,
)
from modules.alerts.models import (
    Alert,
    AlertAudienceCapture,
    AlertRecipient,
)
from modules.alerts.recipient_services import (
    AlertRecipientStateError,
    select_alert_recipients,
)
from modules.families.models import (
    FamilyMembership,
    GuardianRelationship,
    GuardianRole,
    MembershipStatus,
    RelationshipStatus,
)
from modules.messaging.crypto import EnvKeyProvider
from modules.messaging.services import send_message
from modules.messaging.tests.test_m5_child_child_moderation import (
    ChildChildModerationFixtureMixin,
)
from modules.messaging.tests.test_m5_child_adult_moderation import (
    ChildAdultModerationFixtureMixin,
)
from modules.moderation.models import ModerationDecision


PRIORITY_TEXT = "Me dijo: te voy a matar"


class AlertRecipientSelectionTests(
    ChildChildModerationFixtureMixin,
    TestCase,
):
    fixture_prefix = "m7.rec"

    def _make_alert(self):
        sent = send_message(
            conversation_id=self.conversation.pk,
            sender=self.child_a,
            body=PRIORITY_TEXT,
            client_message_id=uuid.uuid4(),
            key_provider=EnvKeyProvider(),
        )
        decision = ModerationDecision.objects.get(
            message=sent.message
        )
        materialize_alerts_for_decision(decision_id=decision.pk)

        alert = Alert.objects.filter(
            trigger_decision=decision,
        ).order_by("pk").first()

        self.assertIsNotNone(alert)
        return alert

    def _expected_guardians(self, alert):
        if alert.subject_child_id == self.child_a.pk:
            return {self.primary_a.pk, self.secondary_a.pk}
        if alert.subject_child_id == self.child_b.pk:
            return {self.primary_b.pk, self.secondary_b.pk}
        self.fail("Alerta atribuida a un menor desconocido.")

    def test_selects_only_historical_guardians(self):
        alert = self._make_alert()

        result = select_alert_recipients(alert_id=alert.pk)

        expected = self._expected_guardians(alert)
        actual = set(
            AlertRecipient.objects.filter(
                alert=alert,
                access_revoked_at__isnull=True,
            ).values_list("recipient_id", flat=True)
        )

        self.assertEqual(result.created, 2)
        self.assertEqual(result.revoked, 0)
        self.assertEqual(actual, expected)
        self.assertEqual(
            set(result.active_recipient_ids), expected
        )

    def test_repeating_selection_does_not_duplicate(self):
        alert = self._make_alert()

        first = select_alert_recipients(alert_id=alert.pk)
        second = select_alert_recipients(alert_id=alert.pk)

        self.assertEqual(first.created, 2)
        self.assertEqual(second.created, 0)
        self.assertEqual(second.revoked, 0)
        self.assertEqual(
            AlertRecipient.objects.filter(alert=alert).count(),
            2,
        )
        self.assertEqual(
            set(first.active_recipient_ids),
            set(second.active_recipient_ids),
        )

    def test_inactive_membership_prevents_new_grant(self):
        alert = self._make_alert()
        guardian_id = sorted(
            self._expected_guardians(alert), key=str
        )[0]

        FamilyMembership.objects.filter(
            user_id=guardian_id,
        ).update(status=MembershipStatus.REMOVED)

        result = select_alert_recipients(alert_id=alert.pk)

        self.assertEqual(result.created, 1)
        self.assertFalse(
            AlertRecipient.objects.filter(
                alert=alert, recipient_id=guardian_id
            ).exists()
        )

    def test_revocation_is_not_automatically_undone(self):
        alert = self._make_alert()
        guardian_id = sorted(
            self._expected_guardians(alert), key=str
        )[0]

        select_alert_recipients(alert_id=alert.pk)

        FamilyMembership.objects.filter(
            user_id=guardian_id,
        ).update(status=MembershipStatus.REMOVED)

        second = select_alert_recipients(alert_id=alert.pk)
        self.assertEqual(second.revoked, 1)

        grant = AlertRecipient.objects.get(
            alert=alert,
            recipient_id=guardian_id,
        )
        self.assertIsNotNone(grant.access_revoked_at)

        FamilyMembership.objects.filter(
            user_id=guardian_id,
        ).update(status=MembershipStatus.ACTIVE)

        third = select_alert_recipients(alert_id=alert.pk)
        grant.refresh_from_db()

        self.assertEqual(third.created, 0)
        self.assertIsNotNone(grant.access_revoked_at)
        self.assertNotIn(
            guardian_id, third.active_recipient_ids
        )

    def test_inactive_account_does_not_receive_grant(self):
        alert = self._make_alert()
        guardian_id = sorted(
            self._expected_guardians(alert), key=str
        )[0]

        User.objects.filter(pk=guardian_id).update(
            is_active=False
        )

        result = select_alert_recipients(alert_id=alert.pk)

        self.assertEqual(result.created, 1)
        self.assertNotIn(
            guardian_id, result.active_recipient_ids
        )

    def test_incomplete_capture_fails_without_grants(self):
        alert = self._make_alert()

        AlertAudienceCapture.objects.filter(
            moderation_decision=alert.trigger_decision,
            subject_child_id=alert.subject_child_id,
        ).update(completed_at=None)

        with self.assertRaises(AlertRecipientStateError):
            select_alert_recipients(alert_id=alert.pk)

        self.assertFalse(
            AlertRecipient.objects.filter(alert=alert).exists()
        )

    def test_revoked_grant_cannot_be_reactivated(self):
        alert = self._make_alert()
        select_alert_recipients(alert_id=alert.pk)

        guardian_id = sorted(
            self._expected_guardians(alert), key=str
        )[0]

        grant = AlertRecipient.objects.get(
            alert=alert,
            recipient_id=guardian_id,
        )

        from django.utils import timezone

        grant.access_revoked_at = timezone.now()
        grant.save(update_fields=["access_revoked_at"])

        result = select_alert_recipients(alert_id=alert.pk)
        grant.refresh_from_db()

        self.assertEqual(result.created, 0)
        self.assertIsNotNone(grant.access_revoked_at)
        self.assertNotIn(
            guardian_id, result.active_recipient_ids
        )


    def _subject_context(self, alert):
        if alert.subject_child_id == self.child_a.pk:
            return (
                self.child_a,
                self.family_a,
                self.primary_a,
                self.secondary_a,
            )
        return (
            self.child_b,
            self.family_b,
            self.primary_b,
            self.secondary_b,
        )

    def test_revoked_relationship_blocks_new_grant(self):
        alert = self._make_alert()
        child, family, primary, secondary = self._subject_context(alert)

        relationship = GuardianRelationship.objects.get(
            family=family,
            child=child,
            guardian=secondary,
            status=RelationshipStatus.ACTIVE,
        )

        GuardianRelationship.objects.filter(
            pk=relationship.pk,
        ).update(
            status=RelationshipStatus.REVOKED,
            revoked_by=primary,
            revoked_at=timezone.now(),
        )

        result = select_alert_recipients(alert_id=alert.pk)

        self.assertEqual(result.created, 1)
        self.assertEqual(
            set(result.active_recipient_ids),
            {primary.pk},
        )
        self.assertFalse(
            AlertRecipient.objects.filter(
                alert=alert,
                recipient=secondary,
            ).exists()
        )

    def test_revoked_relationship_revokes_existing_grant(self):
        alert = self._make_alert()
        child, family, primary, secondary = self._subject_context(alert)

        select_alert_recipients(alert_id=alert.pk)

        relationship = GuardianRelationship.objects.get(
            family=family,
            child=child,
            guardian=secondary,
            status=RelationshipStatus.ACTIVE,
        )

        GuardianRelationship.objects.filter(
            pk=relationship.pk,
        ).update(
            status=RelationshipStatus.REVOKED,
            revoked_by=primary,
            revoked_at=timezone.now(),
        )

        result = select_alert_recipients(alert_id=alert.pk)

        grant = AlertRecipient.objects.get(
            alert=alert,
            recipient=secondary,
        )

        self.assertEqual(result.revoked, 1)
        self.assertIsNotNone(grant.access_revoked_at)
        self.assertNotIn(secondary.pk, result.active_recipient_ids)

        # Simulación de recuperación de la relación original.
        # El grant revocado no debe resucitar.
        GuardianRelationship.objects.filter(
            pk=relationship.pk,
        ).update(
            status=RelationshipStatus.ACTIVE,
            revoked_by=None,
            revoked_at=None,
        )

        replay = select_alert_recipients(alert_id=alert.pk)
        grant.refresh_from_db()

        self.assertEqual(replay.created, 0)
        self.assertIsNotNone(grant.access_revoked_at)
        self.assertNotIn(secondary.pk, replay.active_recipient_ids)

    def test_new_guardian_cannot_receive_old_alert(self):
        alert = self._make_alert()
        child, family, primary, secondary = self._subject_context(alert)

        suffix = uuid.uuid4().hex[:10]
        late = User.objects.create_adult(
            email=f"m7.late.{suffix}@example.com",
            alias=f"m7late{suffix}",
            password="SecurePassword123!",
        )

        FamilyMembership.objects.create(
            family=family,
            user=late,
        )

        GuardianRelationship.objects.create(
            family=family,
            guardian=late,
            child=child,
            role=GuardianRole.SECONDARY,
            created_by=primary,
        )

        result = select_alert_recipients(alert_id=alert.pk)

        self.assertEqual(result.created, 2)
        self.assertEqual(
            set(result.active_recipient_ids),
            {primary.pk, secondary.pk},
        )
        self.assertFalse(
            AlertRecipient.objects.filter(
                alert=alert, recipient=late,
            ).exists()
        )

    def test_other_child_incomplete_capture_blocks_selection(self):
        alert = self._make_alert()

        other_capture = (
            AlertAudienceCapture.objects
            .filter(
                moderation_decision=alert.trigger_decision,
            )
            .exclude(
                subject_child_id=alert.subject_child_id,
            )
            .get()
        )

        AlertAudienceCapture.objects.filter(
            pk=other_capture.pk,
        ).update(completed_at=None)

        with self.assertRaises(AlertRecipientStateError):
            select_alert_recipients(alert_id=alert.pk)

        self.assertFalse(
            AlertRecipient.objects.filter(alert=alert).exists()
        )

    def test_inactive_child_blocks_all_grants(self):
        alert = self._make_alert()

        User.objects.filter(
            pk=alert.subject_child_id,
        ).update(is_active=False)

        result = select_alert_recipients(alert_id=alert.pk)

        self.assertEqual(result.created, 0)
        self.assertEqual(result.active_recipient_ids, ())
        self.assertFalse(
            AlertRecipient.objects.filter(alert=alert).exists()
        )



class AlertRecipientChildAdultTests(
    ChildAdultModerationFixtureMixin,
    TestCase,
):
    """R-04: incluir a todos los tutores históricos elegibles."""

    def setUp(self):
        self.create_fixture(
            prefix=f"m7.rec.ca.{uuid.uuid4().hex[:8]}"
        )
        self.double_guardianship()

    def _make_child_adult_alert(self):
        conversation = self.resolve_guardian_conversation()

        sent = self.send(
            conversation,
            sender=self.child,
            body=PRIORITY_TEXT,
        )

        decision = ModerationDecision.objects.get(
            message=sent.message
        )

        materialize_alerts_for_decision(
            decision_id=decision.pk
        )

        alert = Alert.objects.get(
            trigger_decision=decision,
            subject_child=self.child,
        )

        capture = AlertAudienceCapture.objects.get(
            moderation_decision=decision,
            subject_child=self.child,
        )

        self.assertIsNotNone(capture.completed_at)

        return conversation, alert, capture

    def test_r04_includes_guardian_counterparty(self):
        conversation, alert, capture = self._make_child_adult_alert()

        historical = set(
            capture.candidates.values_list(
                "guardian_id", flat=True
            )
        )

        self.assertIn(conversation.adult_id, historical)

        result = select_alert_recipients(alert_id=alert.pk)

        self.assertEqual(
            set(result.active_recipient_ids),
            historical,
        )
        self.assertTrue(
            AlertRecipient.objects.filter(
                alert=alert,
                recipient_id=conversation.adult_id,
                access_revoked_at__isnull=True,
            ).exists()
        )

    def test_r04_counterparty_remains_when_other_guardians_inactive(self):
        conversation, alert, capture = self._make_child_adult_alert()

        other_guardians = set(
            capture.candidates.exclude(
                guardian_id=conversation.adult_id
            ).values_list("guardian_id", flat=True)
        )

        self.assertTrue(other_guardians)

        User.objects.filter(
            pk__in=other_guardians
        ).update(is_active=False)

        result = select_alert_recipients(alert_id=alert.pk)

        self.assertEqual(
            set(result.active_recipient_ids),
            {conversation.adult_id},
        )
        self.assertEqual(result.created, 1)

        self.assertEqual(
            set(
                AlertRecipient.objects.filter(
                    alert=alert,
                    access_revoked_at__isnull=True,
                ).values_list("recipient_id", flat=True)
            ),
            {conversation.adult_id},
        )
