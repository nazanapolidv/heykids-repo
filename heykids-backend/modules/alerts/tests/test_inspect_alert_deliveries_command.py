"""M7: pruebas de inspección operativa de la outbox."""

import uuid
from datetime import timedelta
from io import StringIO

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import SimpleTestCase, TestCase
from django.utils import timezone

from modules.alerts.materialization_services import (
    materialize_alerts_for_decision,
)
from modules.alerts.models import (
    Alert,
    AlertDelivery,
    AlertDeliveryErrorCode,
    AlertDeliveryStatus,
)
from modules.alerts.recipient_services import (
    select_alert_recipients,
)
from modules.messaging.crypto import EnvKeyProvider
from modules.messaging.services import send_message
from modules.messaging.tests.test_m5_child_child_moderation import (
    ChildChildModerationFixtureMixin,
)
from modules.moderation.models import ModerationDecision


class InspectAlertDeliveriesValidationTests(SimpleTestCase):

    def test_rejects_invalid_threshold(self):
        for value in (0, 1441):
            with self.subTest(value=value):
                with self.assertRaises(CommandError):
                    call_command(
                        "inspect_alert_deliveries",
                        stale_minutes=value,
                        stdout=StringIO(),
                    )


class InspectAlertDeliveriesTests(
    ChildChildModerationFixtureMixin,
    TestCase,
):
    fixture_prefix = "m7.del.inspect"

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

        alert = (
            Alert.objects
            .filter(trigger_decision=decision)
            .order_by("pk")
            .first()
        )

        self.assertIsNotNone(alert)

        select_alert_recipients(alert_id=alert.pk)

        self.delivery = (
            AlertDelivery.objects
            .filter(recipient_grant__alert=alert)
            .order_by("pk")
            .first()
        )

        self.assertIsNotNone(self.delivery)

    def _inspect(self):
        output = StringIO()

        call_command(
            "inspect_alert_deliveries",
            stdout=output,
        )

        return output.getvalue()

    def test_reports_aggregates_without_sensitive_data(self):
        output = self._inspect()

        self.assertIn("ALERT_DELIVERIES ", output)
        self.assertIn("HEALTH ", output)
        self.assertIn("pending=", output)
        self.assertIn("transport_accepted=", output)

        self.assertNotIn(str(self.delivery.pk), output)
        self.assertNotIn(
            str(self.delivery.recipient_grant.recipient_id),
            output,
        )
        self.assertNotIn("te voy a matar", output)

    def test_reports_stale_pending(self):
        AlertDelivery.objects.filter(
            pk=self.delivery.pk,
        ).update(
            created_at=timezone.now() - timedelta(minutes=10),
        )

        output = self._inspect()

        self.assertIn("pending_stale=1", output)

    def test_reports_overdue_retry(self):
        AlertDelivery.objects.filter(
            pk=self.delivery.pk,
        ).update(
            status=AlertDeliveryStatus.RETRY,
            next_attempt_at=(
                timezone.now() - timedelta(minutes=10)
            ),
        )

        output = self._inspect()

        self.assertIn("retry_overdue=1", output)

    def test_reports_expired_lease(self):
        AlertDelivery.objects.filter(
            pk=self.delivery.pk,
        ).update(
            status=AlertDeliveryStatus.PROCESSING,
            next_attempt_at=None,
            lease_token=uuid.uuid4(),
            lease_until=(
                timezone.now() - timedelta(seconds=10)
            ),
        )

        output = self._inspect()

        self.assertIn("leases_expired=1", output)

    def test_reports_exhausted_deliveries(self):
        AlertDelivery.objects.filter(
            pk=self.delivery.pk,
        ).update(
            status=AlertDeliveryStatus.EXHAUSTED,
            next_attempt_at=None,
            last_error_code=(
                AlertDeliveryErrorCode.ATTEMPT_LIMIT
            ),
        )

        output = self._inspect()

        self.assertIn("exhausted=1", output)

    def test_inspection_does_not_modify_outbox(self):
        fields = (
            "pk",
            "status",
            "attempt_count",
            "next_attempt_at",
            "lease_token",
            "lease_until",
            "updated_at",
        )

        before = list(
            AlertDelivery.objects
            .order_by("pk")
            .values_list(*fields)
        )

        self._inspect()

        after = list(
            AlertDelivery.objects
            .order_by("pk")
            .values_list(*fields)
        )

        self.assertEqual(before, after)
