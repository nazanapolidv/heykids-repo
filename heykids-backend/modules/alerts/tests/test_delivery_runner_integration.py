"""M7.4-F: integración real de PostgreSQL, outbox y worker.

Las consultas y transacciones son reales.
El transporte Channels se sustituye por uno de prueba.
"""

import uuid
from datetime import timedelta
from unittest.mock import patch

from django.test import TestCase
from django.utils import timezone

from modules.alerts.delivery_runner import (
    run_alert_delivery_batch,
)
from modules.alerts.materialization_services import (
    materialize_alerts_for_decision,
)
from modules.alerts.models import (
    Alert,
    AlertDelivery,
    AlertDeliveryStatus,
)
from modules.alerts.recipient_services import (
    select_alert_recipients,
)
from modules.alerts.realtime import INTERNAL_ALERTS_REFRESH
from modules.families.models import (
    GuardianRelationship,
    RelationshipStatus,
)
from modules.messaging.crypto import EnvKeyProvider
from modules.messaging.realtime import messaging_user_group_name
from modules.messaging.services import send_message
from modules.messaging.tests.test_m5_child_child_moderation import (
    ChildChildModerationFixtureMixin,
)
from modules.moderation.models import ModerationDecision


class RecordingLayer:
    def __init__(self):
        self.events = []

    async def group_send(self, group, event):
        self.events.append((group, event))


class AlertDeliveryRunnerIntegrationTests(
    ChildChildModerationFixtureMixin,
    TestCase,
):
    fixture_prefix = "m7.dlv.int"

    def setUp(self):
        sent = send_message(
            conversation_id=self.conversation.pk,
            sender=self.child_a,
            body="Me dijo: te voy a matar",
            client_message_id=uuid.uuid4(),
            key_provider=EnvKeyProvider(),
        )

        decision = ModerationDecision.objects.get(
            message=sent.message,
        )

        materialize_alerts_for_decision(
            decision_id=decision.pk,
        )

        self.alert = (
            Alert.objects
            .filter(trigger_decision=decision)
            .order_by("pk")
            .first()
        )
        self.assertIsNotNone(self.alert)

        select_alert_recipients(
            alert_id=self.alert.pk,
        )

        self.deliveries = list(
            AlertDelivery.objects.filter(
                recipient_grant__alert=self.alert,
            )
            .select_related("recipient_grant")
            .order_by("pk")
        )

        self.assertTrue(self.deliveries)
        self.delivery = self.deliveries[0]

    def test_batch_publishes_and_confirms_authorized_grants(self):
        layer = RecordingLayer()

        with patch(
            "modules.alerts.realtime.get_channel_layer",
            return_value=layer,
        ):
            result = run_alert_delivery_batch(limit=50)

        self.assertEqual(
            result.scanned,
            len(self.deliveries),
        )
        self.assertEqual(
            result.transport_accepted,
            len(self.deliveries),
        )
        self.assertEqual(result.transport_failed, 0)
        self.assertEqual(result.completion_not_applied, 0)

        expected = set()

        for delivery in self.deliveries:
            delivery.refresh_from_db()

            self.assertEqual(
                delivery.status,
                AlertDeliveryStatus.TRANSPORT_ACCEPTED,
            )
            self.assertIsNotNone(
                delivery.transport_accepted_at,
            )
            self.assertIsNone(delivery.lease_token)

            delivery.recipient_grant.refresh_from_db()
            self.assertIsNone(
                delivery.recipient_grant.read_at,
            )

            expected.add((
                messaging_user_group_name(
                    delivery.recipient_grant.recipient_id,
                ),
                str(delivery.pk),
            ))

        observed = set()

        for group, event in layer.events:
            self.assertEqual(
                set(event),
                {"type", "delivery_id"},
            )
            self.assertEqual(
                event["type"],
                INTERNAL_ALERTS_REFRESH,
            )
            observed.add((
                group,
                event["delivery_id"],
            ))

        self.assertEqual(observed, expected)
        self.assertEqual(
            len(layer.events),
            len(self.deliveries),
        )

    def test_transport_unavailable_schedules_retry(self):
        with patch(
            "modules.alerts.realtime.get_channel_layer",
            return_value=None,
        ), patch(
            "modules.alerts.realtime.logger",
        ):
            result = run_alert_delivery_batch(limit=50)

        self.assertEqual(
            result.transport_failed,
            len(self.deliveries),
        )
        self.assertEqual(result.transport_accepted, 0)

        for delivery in self.deliveries:
            delivery.refresh_from_db()

            self.assertEqual(
                delivery.status,
                AlertDeliveryStatus.RETRY,
            )
            self.assertEqual(delivery.attempt_count, 1)
            self.assertGreater(
                delivery.next_attempt_at,
                timezone.now(),
            )
            self.assertIsNone(delivery.lease_token)

    def test_revoked_guardian_is_not_published(self):
        revoked = self.delivery

        relationship_id = (
            revoked.recipient_grant
            .audience_candidate
            .guardian_relationship_id
        )

        GuardianRelationship.objects.filter(
            pk=relationship_id,
        ).update(
            status=RelationshipStatus.REVOKED,
            revoked_at=timezone.now(),
            revoked_by_id=(
                revoked.recipient_grant.recipient_id
            ),
        )

        layer = RecordingLayer()

        with patch(
            "modules.alerts.realtime.get_channel_layer",
            return_value=layer,
        ):
            run_alert_delivery_batch(limit=50)

        revoked.refresh_from_db()

        self.assertEqual(
            revoked.status,
            AlertDeliveryStatus.CANCELLED,
        )
        self.assertEqual(revoked.attempt_count, 0)

        self.assertFalse(
            any(
                event["delivery_id"] == str(revoked.pk)
                for _, event in layer.events
            )
        )

    def test_crash_after_publication_recovers_expired_lease(self):
        layer = RecordingLayer()
        delivery_id = self.delivery.pk

        with patch(
            "modules.alerts.delivery_runner."
            "get_due_alert_delivery_ids",
            return_value=(delivery_id,),
        ), patch(
            "modules.alerts.realtime.get_channel_layer",
            return_value=layer,
        ), patch(
            "modules.alerts.delivery_runner."
            "complete_alert_delivery_attempt",
            side_effect=RuntimeError(
                "synthetic completion interruption"
            ),
        ):
            with self.assertRaises(RuntimeError):
                run_alert_delivery_batch(limit=1)

        self.delivery.refresh_from_db()

        self.assertEqual(
            self.delivery.status,
            AlertDeliveryStatus.PROCESSING,
        )
        self.assertEqual(self.delivery.attempt_count, 1)
        self.assertEqual(len(layer.events), 1)

        # Simular vencimiento de la reserva.
        AlertDelivery.objects.filter(
            pk=delivery_id,
        ).update(
            lease_until=(
                timezone.now() - timedelta(seconds=1)
            )
        )

        with patch(
            "modules.alerts.delivery_runner."
            "get_due_alert_delivery_ids",
            return_value=(delivery_id,),
        ), patch(
            "modules.alerts.realtime.get_channel_layer",
            return_value=layer,
        ):
            result = run_alert_delivery_batch(limit=1)

        self.delivery.refresh_from_db()

        self.assertEqual(result.transport_accepted, 1)
        self.assertEqual(
            self.delivery.status,
            AlertDeliveryStatus.TRANSPORT_ACCEPTED,
        )
        self.assertEqual(self.delivery.attempt_count, 2)

        # La publicación puede repetirse; la outbox no.
        self.assertEqual(len(layer.events), 2)
        self.assertEqual(
            layer.events[0],
            layer.events[1],
        )
        self.assertEqual(
            AlertDelivery.objects.filter(
                recipient_grant=self.delivery.recipient_grant,
            ).count(),
            1,
        )
