"""M7.2: selección automática post-commit y recuperación idempotente."""

import uuid
from unittest.mock import patch

from django.test import TestCase

from modules.alerts.integration import (
    process_alerts_and_risk_after_commit,
)
from modules.alerts.models import (
    Alert,
    AlertAudienceCapture,
    AlertRecipient,
)
from modules.messaging.crypto import EnvKeyProvider
from modules.messaging.services import send_message
from modules.messaging.tests.test_m5_child_child_moderation import (
    ChildChildModerationFixtureMixin,
)
from modules.moderation.models import ModerationDecision


PRIORITY_TEXT = "Me dijo: te voy a matar"


class AlertRecipientPipelineTests(
    ChildChildModerationFixtureMixin,
    TestCase,
):
    fixture_prefix = "m7.rec.pipeline"

    def _send(self):
        return send_message(
            conversation_id=self.conversation.pk,
            sender=self.child_a,
            body=PRIORITY_TEXT,
            client_message_id=uuid.uuid4(),
            key_provider=EnvKeyProvider(),
        )

    def _assert_recipients_match_history(self, decision):
        alerts = list(
            Alert.objects.filter(trigger_decision=decision)
        )
        self.assertTrue(alerts)

        for alert in alerts:
            capture = AlertAudienceCapture.objects.get(
                moderation_decision=decision,
                subject_child_id=alert.subject_child_id,
            )
            self.assertIsNotNone(capture.completed_at)

            expected = set(
                capture.candidates.values_list(
                    "guardian_id", flat=True
                )
            )
            actual = set(
                AlertRecipient.objects.filter(
                    alert=alert,
                    access_revoked_at__isnull=True,
                ).values_list("recipient_id", flat=True)
            )

            self.assertEqual(actual, expected)

    def test_priority_selects_recipients_despite_risk_failure(self):
        with patch(
            "modules.alerts.integration.process_risk_after_commit",
            return_value=False,
        ), patch(
            "modules.messaging.services.dispatch_message_created",
        ), self.captureOnCommitCallbacks(execute=True):
            sent = self._send()

        decision = ModerationDecision.objects.get(
            message=sent.message
        )

        self._assert_recipients_match_history(decision)

        original_grants = set(
            AlertRecipient.objects.values_list(
                "pk", flat=True
            )
        )
        self.assertTrue(original_grants)

        # Reprocesar una decisión no duplica los grants.
        with patch(
            "modules.alerts.integration.process_risk_after_commit",
            return_value=False,
        ):
            result = process_alerts_and_risk_after_commit(
                decision_id=decision.pk
            )

        self.assertFalse(result)
        self.assertEqual(
            original_grants,
            set(
                AlertRecipient.objects.values_list(
                    "pk", flat=True
                )
            ),
        )

    def test_selection_failure_is_recoverable(self):
        with patch(
            "modules.alerts.integration.process_risk_after_commit",
            return_value=True,
        ), patch(
            "modules.alerts.integration.select_alert_recipients",
            side_effect=RuntimeError("texto privado sintético"),
        ), patch(
            "modules.alerts.integration.logger"
        ) as logger, patch(
            "modules.messaging.services.dispatch_message_created",
        ), self.captureOnCommitCallbacks(execute=True):
            sent = self._send()

        decision = ModerationDecision.objects.get(
            message=sent.message
        )

        self.assertTrue(
            Alert.objects.filter(
                trigger_decision=decision
            ).exists()
        )
        self.assertFalse(
            AlertRecipient.objects.filter(
                alert__trigger_decision=decision
            ).exists()
        )

        self.assertTrue(logger.error.called)
        self.assertNotIn(
            "texto privado sintético",
            str(logger.error.call_args_list),
        )

        # Reintento con servicio real: completa los grants.
        with patch(
            "modules.alerts.integration.process_risk_after_commit",
            return_value=True,
        ):
            result = process_alerts_and_risk_after_commit(
                decision_id=decision.pk
            )

        self.assertTrue(result)
        self._assert_recipients_match_history(decision)

    def test_reconciliation_restores_missing_delivery_outbox(self):
        """Recuperación completa: decisión, grants y outbox."""

        from io import StringIO

        from django.core.management import call_command

        from modules.alerts.models import AlertDelivery

        # El evento se confirma, pero falla la selección.
        with patch(
            "modules.alerts.integration.process_risk_after_commit",
            return_value=True,
        ), patch(
            "modules.alerts.integration.select_alert_recipients",
            side_effect=RuntimeError("synthetic selection failure"),
        ), patch(
            "modules.messaging.services.dispatch_message_created",
        ), self.captureOnCommitCallbacks(execute=True):
            sent = self._send()

        decision = ModerationDecision.objects.get(
            message=sent.message,
        )

        self.assertTrue(
            Alert.objects.filter(
                trigger_decision=decision,
            ).exists()
        )

        self.assertFalse(
            AlertRecipient.objects.filter(
                alert__trigger_decision=decision,
            ).exists()
        )

        deliveries = AlertDelivery.objects.filter(
            recipient_grant__alert__trigger_decision=decision,
        )

        self.assertFalse(deliveries.exists())

        # Reconciliación mediante el comando real.
        output = StringIO()

        with patch(
            "modules.alerts.integration.process_risk_after_commit",
            return_value=True,
        ):
            call_command(
                "reconcile_alerts",
                since="2000-01-01T00:00:00+00:00",
                batch_size=100,
                stdout=output,
            )

        self.assertIn("fallidas=0", output.getvalue())

        grants = AlertRecipient.objects.filter(
            alert__trigger_decision=decision,
            access_revoked_at__isnull=True,
        )

        self.assertTrue(grants.exists())

        grant_ids = set(
            grants.values_list("pk", flat=True)
        )

        delivery_grant_ids = set(
            deliveries.values_list(
                "recipient_grant_id",
                flat=True,
            )
        )

        # Cada concesión recuperada tiene un trabajo durable.
        self.assertEqual(
            delivery_grant_ids,
            grant_ids,
        )

        delivery_ids_before = set(
            deliveries.values_list("pk", flat=True)
        )

        # Una segunda reconciliación no crea duplicados.
        with patch(
            "modules.alerts.integration.process_risk_after_commit",
            return_value=True,
        ):
            call_command(
                "reconcile_alerts",
                since="2000-01-01T00:00:00+00:00",
                batch_size=100,
                stdout=StringIO(),
            )

        self.assertEqual(
            delivery_ids_before,
            set(deliveries.values_list("pk", flat=True)),
        )
