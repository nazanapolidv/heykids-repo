"""M7.4: integridad PostgreSQL de la outbox de alertas."""

import uuid
from datetime import timedelta
from unittest.mock import patch

from django.db import IntegrityError, transaction
from django.test import TestCase
from django.utils import timezone

from modules.alerts.materialization_services import (
    materialize_alerts_for_decision,
)
from modules.alerts.models import (
    Alert,
    AlertDelivery,
    AlertDeliveryChannel,
    AlertDeliveryErrorCode,
    AlertDeliveryStatus,
    AlertRecipient,
)
from modules.alerts.delivery_processing_services import (
    claim_alert_delivery,
    complete_alert_delivery_attempt,
    get_due_alert_delivery_ids,
)
from modules.alerts.realtime_services import can_receive_alert_refresh
from modules.alerts.recipient_services import select_alert_recipients
from modules.families.models import (
    GuardianRelationship,
    RelationshipStatus,
)
from modules.messaging.crypto import EnvKeyProvider
from modules.messaging.services import send_message
from modules.messaging.tests.test_m5_child_child_moderation import (
    ChildChildModerationFixtureMixin,
)
from modules.moderation.models import ModerationDecision


class AlertDeliveryModelTests(
    ChildChildModerationFixtureMixin,
    TestCase,
):
    fixture_prefix = "m7.delivery.model"

    def setUp(self):
        sent = send_message(
            conversation_id=self.conversation.pk,
            sender=self.child_a,
            body="Me dijo: te voy a matar",
            client_message_id=uuid.uuid4(),
            key_provider=EnvKeyProvider(),
        )

        decision = ModerationDecision.objects.get(
            message=sent.message
        )

        materialize_alerts_for_decision(
            decision_id=decision.pk
        )

        alert = (
            Alert.objects.filter(
                trigger_decision=decision
            )
            .order_by("pk")
            .first()
        )
        self.assertIsNotNone(alert)

        select_alert_recipients(alert_id=alert.pk)

        self.grant = (
            AlertRecipient.objects.filter(alert=alert)
            .order_by("pk")
            .first()
        )
        self.assertIsNotNone(self.grant)

        # La selección debe haber creado el trabajo durable.
        self.delivery = AlertDelivery.objects.get(
            recipient_grant=self.grant,
            channel=AlertDeliveryChannel.WS_REFRESH,
        )

    def test_pending_delivery_defaults(self):
        delivery = self.delivery

        self.assertEqual(
            delivery.channel, AlertDeliveryChannel.WS_REFRESH
        )
        self.assertEqual(
            delivery.status, AlertDeliveryStatus.PENDING
        )
        self.assertEqual(delivery.attempt_count, 0)
        self.assertIsNotNone(delivery.next_attempt_at)
        self.assertIsNone(delivery.lease_token)
        self.assertIsNone(delivery.lease_until)
        self.assertIsNone(delivery.transport_accepted_at)

    def test_duplicate_grant_channel_is_rejected(self):
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                AlertDelivery.objects.create(
                    recipient_grant=self.grant,
                    channel=AlertDeliveryChannel.WS_REFRESH,
                )

        self.assertEqual(
            AlertDelivery.objects.filter(
                recipient_grant=self.grant
            ).count(),
            1,
        )

    def test_invalid_status_is_rejected_by_database(self):
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                AlertDelivery.objects.filter(
                    pk=self.delivery.pk
                ).update(status="INVALID_STATE")

    def test_processing_requires_valid_lease(self):
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                AlertDelivery.objects.filter(
                    pk=self.delivery.pk
                ).update(
                    status=AlertDeliveryStatus.PROCESSING
                )

        AlertDelivery.objects.filter(
            pk=self.delivery.pk
        ).update(
            status=AlertDeliveryStatus.PROCESSING,
            lease_token=uuid.uuid4(),
            lease_until=timezone.now() + timedelta(minutes=1),
        )

        self.delivery.refresh_from_db()
        self.assertIsNotNone(self.delivery.lease_token)
        self.assertIsNotNone(self.delivery.lease_until)

    def test_transport_acceptance_requires_timestamp(self):
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                AlertDelivery.objects.filter(
                    pk=self.delivery.pk
                ).update(
                    status=AlertDeliveryStatus.TRANSPORT_ACCEPTED
                )

        accepted_at = timezone.now()

        AlertDelivery.objects.filter(
            pk=self.delivery.pk
        ).update(
            status=AlertDeliveryStatus.TRANSPORT_ACCEPTED,
            transport_accepted_at=accepted_at,
            next_attempt_at=None,
        )

        self.delivery.refresh_from_db()
        self.assertEqual(
            self.delivery.transport_accepted_at,
            accepted_at,
        )

        self.grant.refresh_from_db()
        self.assertIsNone(self.grant.read_at)

    def test_error_code_cannot_store_arbitrary_text(self):
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                AlertDelivery.objects.filter(
                    pk=self.delivery.pk
                ).update(
                    last_error_code="raw sensitive error message"
                )

        AlertDelivery.objects.filter(
            pk=self.delivery.pk
        ).update(
            status=AlertDeliveryStatus.RETRY,
            last_error_code=(
                AlertDeliveryErrorCode.TRANSPORT_UNAVAILABLE
            ),
        )

        self.delivery.refresh_from_db()
        self.assertEqual(
            self.delivery.status,
            AlertDeliveryStatus.RETRY,
        )


    def _revoke_guardianship(self):
        relationship = (
            self.grant.audience_candidate.guardian_relationship
        )

        GuardianRelationship.objects.filter(
            pk=relationship.pk
        ).update(
            status=RelationshipStatus.REVOKED,
            revoked_at=timezone.now(),
            revoked_by_id=self.grant.recipient_id,
        )

        return relationship

    def test_selection_does_not_duplicate_delivery(self):
        original_id = self.delivery.pk

        result = select_alert_recipients(
            alert_id=self.grant.alert_id
        )

        self.assertEqual(result.created, 0)

        deliveries = AlertDelivery.objects.filter(
            recipient_grant=self.grant
        )

        self.assertEqual(deliveries.count(), 1)
        self.assertEqual(deliveries.get().pk, original_id)

    def test_selection_recovers_missing_delivery(self):
        self.delivery.delete()

        result = select_alert_recipients(
            alert_id=self.grant.alert_id
        )

        self.assertEqual(result.created, 0)

        delivery = AlertDelivery.objects.get(
            recipient_grant=self.grant
        )
        self.assertEqual(
            delivery.status,
            AlertDeliveryStatus.PENDING,
        )

    def test_revocation_cancels_pending_delivery(self):
        self._revoke_guardianship()

        result = select_alert_recipients(
            alert_id=self.grant.alert_id
        )

        self.assertIn(result.revoked, (0, 1))

        self.grant.refresh_from_db()
        self.delivery.refresh_from_db()

        self.assertIsNotNone(
            self.grant.access_revoked_at
        )
        self.assertEqual(
            self.delivery.status,
            AlertDeliveryStatus.CANCELLED,
        )
        self.assertEqual(
            self.delivery.last_error_code,
            AlertDeliveryErrorCode.AUTHORIZATION_LOST,
        )
        self.assertIsNone(self.delivery.next_attempt_at)
        self.assertIsNone(self.delivery.lease_token)
        self.assertIsNone(self.delivery.lease_until)

    def test_cancelled_delivery_is_not_reactivated(self):
        relationship = self._revoke_guardianship()

        select_alert_recipients(
            alert_id=self.grant.alert_id
        )

        GuardianRelationship.objects.filter(
            pk=relationship.pk
        ).update(
            status=RelationshipStatus.ACTIVE,
            revoked_at=None,
            revoked_by=None,
        )

        select_alert_recipients(
            alert_id=self.grant.alert_id
        )

        self.grant.refresh_from_db()
        self.delivery.refresh_from_db()

        self.assertIsNotNone(
            self.grant.access_revoked_at
        )
        self.assertEqual(
            self.delivery.status,
            AlertDeliveryStatus.CANCELLED,
        )
        self.assertEqual(
            AlertDelivery.objects.filter(
                recipient_grant=self.grant
            ).count(),
            1,
        )

    def test_accepted_delivery_preserves_history_on_revocation(self):
        accepted_at = timezone.now()

        AlertDelivery.objects.filter(
            pk=self.delivery.pk
        ).update(
            status=AlertDeliveryStatus.TRANSPORT_ACCEPTED,
            transport_accepted_at=accepted_at,
            next_attempt_at=None,
        )

        self._revoke_guardianship()

        select_alert_recipients(
            alert_id=self.grant.alert_id
        )

        self.delivery.refresh_from_db()

        self.assertEqual(
            self.delivery.status,
            AlertDeliveryStatus.TRANSPORT_ACCEPTED,
        )
        self.assertEqual(
            self.delivery.transport_accepted_at,
            accepted_at,
        )

    def test_outbox_failure_rolls_back_new_grants(self):
        sent = send_message(
            conversation_id=self.conversation.pk,
            sender=self.child_a,
            body="Me dijo: te voy a matar",
            client_message_id=uuid.uuid4(),
            key_provider=EnvKeyProvider(),
        )

        decision = ModerationDecision.objects.get(
            message=sent.message
        )

        materialize_alerts_for_decision(
            decision_id=decision.pk
        )

        alert = (
            Alert.objects.filter(trigger_decision=decision)
            .order_by("pk")
            .first()
        )

        self.assertIsNotNone(alert)

        with patch(
            "modules.alerts.recipient_services."
            "AlertDelivery.objects.get_or_create",
            side_effect=RuntimeError("synthetic-outbox-failure"),
        ):
            with self.assertRaises(RuntimeError):
                select_alert_recipients(alert_id=alert.pk)

        self.assertFalse(
            AlertRecipient.objects.filter(alert=alert).exists()
        )
        self.assertFalse(
            AlertDelivery.objects.filter(
                recipient_grant__alert=alert
            ).exists()
        )


    def test_worker_claim_acquires_lease(self):
        claim = claim_alert_delivery(
            delivery_id=self.delivery.pk
        )

        self.assertIsNotNone(claim)
        self.assertEqual(claim.attempt_count, 1)

        self.delivery.refresh_from_db()

        self.assertEqual(
            self.delivery.status,
            AlertDeliveryStatus.PROCESSING,
        )
        self.assertEqual(
            self.delivery.lease_token,
            claim.lease_token,
        )
        self.assertIsNotNone(self.delivery.lease_until)

        self.assertIsNone(
            claim_alert_delivery(
                delivery_id=self.delivery.pk
            )
        )

    def test_worker_acceptance_is_not_read_receipt(self):
        claim = claim_alert_delivery(
            delivery_id=self.delivery.pk
        )

        completed = complete_alert_delivery_attempt(
            delivery_id=claim.delivery_id,
            lease_token=claim.lease_token,
            transport_accepted=True,
        )

        self.assertTrue(completed)

        self.delivery.refresh_from_db()
        self.grant.refresh_from_db()

        self.assertEqual(
            self.delivery.status,
            AlertDeliveryStatus.TRANSPORT_ACCEPTED,
        )
        self.assertIsNotNone(
            self.delivery.transport_accepted_at
        )
        self.assertIsNone(self.grant.read_at)

        # Un resultado repetido no cambia el historial.
        self.assertFalse(
            complete_alert_delivery_attempt(
                delivery_id=claim.delivery_id,
                lease_token=claim.lease_token,
                transport_accepted=True,
            )
        )

    def test_worker_failure_schedules_retry(self):
        first = claim_alert_delivery(
            delivery_id=self.delivery.pk
        )

        self.assertTrue(
            complete_alert_delivery_attempt(
                delivery_id=first.delivery_id,
                lease_token=first.lease_token,
                transport_accepted=False,
                error_code=(
                    AlertDeliveryErrorCode.TRANSPORT_UNAVAILABLE
                ),
            )
        )

        self.delivery.refresh_from_db()

        self.assertEqual(
            self.delivery.status,
            AlertDeliveryStatus.RETRY,
        )
        self.assertGreater(
            self.delivery.next_attempt_at,
            timezone.now(),
        )

        self.assertIsNone(
            claim_alert_delivery(
                delivery_id=self.delivery.pk
            )
        )

        AlertDelivery.objects.filter(
            pk=self.delivery.pk
        ).update(
            next_attempt_at=(
                timezone.now() - timedelta(seconds=1)
            )
        )

        second = claim_alert_delivery(
            delivery_id=self.delivery.pk
        )

        self.assertIsNotNone(second)
        self.assertEqual(second.attempt_count, 2)
        self.assertNotEqual(
            first.lease_token,
            second.lease_token,
        )

    def test_worker_recovers_expired_lease(self):
        first = claim_alert_delivery(
            delivery_id=self.delivery.pk
        )

        AlertDelivery.objects.filter(
            pk=self.delivery.pk
        ).update(
            lease_until=(
                timezone.now() - timedelta(seconds=1)
            )
        )

        second = claim_alert_delivery(
            delivery_id=self.delivery.pk
        )

        self.assertIsNotNone(second)
        self.assertEqual(second.attempt_count, 2)
        self.assertNotEqual(
            first.lease_token,
            second.lease_token,
        )

        self.assertFalse(
            complete_alert_delivery_attempt(
                delivery_id=first.delivery_id,
                lease_token=first.lease_token,
                transport_accepted=True,
            )
        )

        self.assertTrue(
            complete_alert_delivery_attempt(
                delivery_id=second.delivery_id,
                lease_token=second.lease_token,
                transport_accepted=True,
            )
        )

    def test_worker_revocation_before_claim_cancels(self):
        self._revoke_guardianship()

        claim = claim_alert_delivery(
            delivery_id=self.delivery.pk
        )

        self.assertIsNone(claim)

        self.delivery.refresh_from_db()

        self.assertEqual(
            self.delivery.status,
            AlertDeliveryStatus.CANCELLED,
        )
        self.assertIsNone(self.delivery.lease_token)
        self.assertIsNone(self.delivery.next_attempt_at)

    def test_worker_revocation_after_claim_blocks_completion(self):
        claim = claim_alert_delivery(
            delivery_id=self.delivery.pk
        )

        self._revoke_guardianship()

        completed = complete_alert_delivery_attempt(
            delivery_id=claim.delivery_id,
            lease_token=claim.lease_token,
            transport_accepted=True,
        )

        self.assertFalse(completed)

        self.delivery.refresh_from_db()

        self.assertEqual(
            self.delivery.status,
            AlertDeliveryStatus.CANCELLED,
        )
        self.assertIsNone(
            self.delivery.transport_accepted_at
        )

    def test_worker_exhausts_after_fifth_failure(self):
        AlertDelivery.objects.filter(
            pk=self.delivery.pk
        ).update(attempt_count=4)

        claim = claim_alert_delivery(
            delivery_id=self.delivery.pk
        )

        self.assertEqual(claim.attempt_count, 5)

        self.assertTrue(
            complete_alert_delivery_attempt(
                delivery_id=claim.delivery_id,
                lease_token=claim.lease_token,
                transport_accepted=False,
                error_code=(
                    AlertDeliveryErrorCode.TRANSPORT_FAILED
                ),
            )
        )

        self.delivery.refresh_from_db()

        self.assertEqual(
            self.delivery.status,
            AlertDeliveryStatus.EXHAUSTED,
        )
        self.assertIsNone(self.delivery.next_attempt_at)

        self.assertIsNone(
            claim_alert_delivery(
                delivery_id=self.delivery.pk
            )
        )

    def test_worker_rejects_uncontrolled_error_codes(self):
        claim = claim_alert_delivery(
            delivery_id=self.delivery.pk
        )

        with self.assertRaises(ValueError):
            complete_alert_delivery_attempt(
                delivery_id=claim.delivery_id,
                lease_token=claim.lease_token,
                transport_accepted=False,
                error_code="private-error-detail",
            )

        self.delivery.refresh_from_db()

        self.assertEqual(
            self.delivery.status,
            AlertDeliveryStatus.PROCESSING,
        )
        self.assertEqual(
            self.delivery.lease_token,
            claim.lease_token,
        )

    def test_due_scan_includes_expired_leases(self):
        due = get_due_alert_delivery_ids(limit=100)

        self.assertIn(self.delivery.pk, due)

        claim = claim_alert_delivery(
            delivery_id=self.delivery.pk
        )

        self.assertIsNotNone(claim)

        due = get_due_alert_delivery_ids(limit=100)
        self.assertNotIn(self.delivery.pk, due)

        AlertDelivery.objects.filter(
            pk=self.delivery.pk
        ).update(
            lease_until=(
                timezone.now() - timedelta(seconds=1)
            )
        )

        due = get_due_alert_delivery_ids(limit=100)
        self.assertIn(self.delivery.pk, due)


    def test_refresh_requires_active_delivery(self):
        self.assertFalse(
            can_receive_alert_refresh(
                delivery_id=self.delivery.pk,
                recipient_id=self.grant.recipient_id,
            )
        )

        claim = claim_alert_delivery(
            delivery_id=self.delivery.pk
        )

        self.assertIsNotNone(claim)

        self.assertTrue(
            can_receive_alert_refresh(
                delivery_id=self.delivery.pk,
                recipient_id=self.grant.recipient_id,
            )
        )

        self.assertTrue(
            complete_alert_delivery_attempt(
                delivery_id=claim.delivery_id,
                lease_token=claim.lease_token,
                transport_accepted=True,
            )
        )

        self.assertTrue(
            can_receive_alert_refresh(
                delivery_id=self.delivery.pk,
                recipient_id=self.grant.recipient_id,
            )
        )

    def test_refresh_denies_other_users(self):
        claim = claim_alert_delivery(
            delivery_id=self.delivery.pk
        )

        self.assertIsNotNone(claim)

        self.assertFalse(
            can_receive_alert_refresh(
                delivery_id=self.delivery.pk,
                recipient_id=self.child_a.pk,
            )
        )

        self.assertFalse(
            can_receive_alert_refresh(
                delivery_id=uuid.uuid4(),
                recipient_id=self.grant.recipient_id,
            )
        )

    def test_refresh_denied_after_guardianship_revocation(self):
        claim = claim_alert_delivery(
            delivery_id=self.delivery.pk
        )

        self.assertIsNotNone(claim)

        self._revoke_guardianship()

        self.assertFalse(
            can_receive_alert_refresh(
                delivery_id=self.delivery.pk,
                recipient_id=self.grant.recipient_id,
            )
        )

    def test_refresh_denied_after_delivery_cancellation(self):
        claim = claim_alert_delivery(
            delivery_id=self.delivery.pk
        )

        self.assertIsNotNone(claim)

        AlertDelivery.objects.filter(
            pk=self.delivery.pk
        ).update(
            status=AlertDeliveryStatus.CANCELLED,
            lease_token=None,
            lease_until=None,
            next_attempt_at=None,
            last_error_code=(
                AlertDeliveryErrorCode.AUTHORIZATION_LOST
            ),
        )

        self.assertFalse(
            can_receive_alert_refresh(
                delivery_id=self.delivery.pk,
                recipient_id=self.grant.recipient_id,
            )
        )
