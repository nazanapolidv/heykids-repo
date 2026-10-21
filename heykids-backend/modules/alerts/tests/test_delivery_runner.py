"""M7.4-E: ejecución controlada y segura de lotes."""

import io
import uuid
from unittest.mock import patch

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import SimpleTestCase

from modules.alerts.delivery_processing_services import (
    ClaimedAlertDelivery,
)
from modules.alerts.delivery_runner import run_alert_delivery_batch


class AlertDeliveryRunnerTests(SimpleTestCase):

    def setUp(self):
        self.delivery_id = uuid.uuid4()
        self.claim = ClaimedAlertDelivery(
            delivery_id=self.delivery_id,
            lease_token=uuid.uuid4(),
            alert_id=uuid.uuid4(),
            recipient_id=uuid.uuid4(),
            attempt_count=1,
        )

    def test_successful_publication_and_completion(self):
        with patch(
            "modules.alerts.delivery_runner."
            "get_due_alert_delivery_ids",
            return_value=(self.delivery_id,),
        ), patch(
            "modules.alerts.delivery_runner."
            "claim_alert_delivery",
            return_value=self.claim,
        ), patch(
            "modules.alerts.delivery_runner."
            "publish_alert_refresh",
            return_value=True,
        ) as publish, patch(
            "modules.alerts.delivery_runner."
            "complete_alert_delivery_attempt",
            return_value=True,
        ) as complete:
            result = run_alert_delivery_batch(limit=1)

        self.assertEqual(result.scanned, 1)
        self.assertEqual(result.claimed, 1)
        self.assertEqual(result.transport_accepted, 1)
        self.assertEqual(result.transport_failed, 0)

        publish.assert_called_once_with(
            delivery_id=self.claim.delivery_id,
            recipient_id=self.claim.recipient_id,
        )
        complete.assert_called_once_with(
            delivery_id=self.claim.delivery_id,
            lease_token=self.claim.lease_token,
            transport_accepted=True,
            error_code=None,
        )

    def test_transport_failure_is_recorded(self):
        with patch(
            "modules.alerts.delivery_runner."
            "get_due_alert_delivery_ids",
            return_value=(self.delivery_id,),
        ), patch(
            "modules.alerts.delivery_runner."
            "claim_alert_delivery",
            return_value=self.claim,
        ), patch(
            "modules.alerts.delivery_runner."
            "publish_alert_refresh",
            return_value=False,
        ), patch(
            "modules.alerts.delivery_runner."
            "complete_alert_delivery_attempt",
            return_value=True,
        ) as complete:
            result = run_alert_delivery_batch(limit=1)

        self.assertEqual(result.transport_failed, 1)
        self.assertEqual(result.transport_accepted, 0)

        self.assertFalse(
            complete.call_args.kwargs["transport_accepted"]
        )
        self.assertEqual(
            complete.call_args.kwargs["error_code"],
            "TRANSPORT_FAILED",
        )

    def test_publisher_exception_does_not_leak_message(self):
        with patch(
            "modules.alerts.delivery_runner."
            "get_due_alert_delivery_ids",
            return_value=(self.delivery_id,),
        ), patch(
            "modules.alerts.delivery_runner."
            "claim_alert_delivery",
            return_value=self.claim,
        ), patch(
            "modules.alerts.delivery_runner."
            "publish_alert_refresh",
            side_effect=RuntimeError("PRIVATE-SYNTHETIC"),
        ), patch(
            "modules.alerts.delivery_runner."
            "complete_alert_delivery_attempt",
            return_value=True,
        ), patch(
            "modules.alerts.delivery_runner.logger"
        ) as logger:
            result = run_alert_delivery_batch(limit=1)

        self.assertEqual(result.transport_failed, 1)
        self.assertTrue(logger.error.called)
        self.assertNotIn(
            "PRIVATE-SYNTHETIC",
            str(logger.error.call_args_list),
        )

    def test_unclaimed_job_is_skipped(self):
        with patch(
            "modules.alerts.delivery_runner."
            "get_due_alert_delivery_ids",
            return_value=(self.delivery_id,),
        ), patch(
            "modules.alerts.delivery_runner."
            "claim_alert_delivery",
            return_value=None,
        ), patch(
            "modules.alerts.delivery_runner."
            "publish_alert_refresh",
        ) as publish, patch(
            "modules.alerts.delivery_runner."
            "complete_alert_delivery_attempt",
        ) as complete:
            result = run_alert_delivery_batch(limit=1)

        self.assertEqual(result.skipped, 1)
        self.assertEqual(result.claimed, 0)
        publish.assert_not_called()
        complete.assert_not_called()

    def test_lost_lease_is_not_counted_as_accepted(self):
        with patch(
            "modules.alerts.delivery_runner."
            "get_due_alert_delivery_ids",
            return_value=(self.delivery_id,),
        ), patch(
            "modules.alerts.delivery_runner."
            "claim_alert_delivery",
            return_value=self.claim,
        ), patch(
            "modules.alerts.delivery_runner."
            "publish_alert_refresh",
            return_value=True,
        ), patch(
            "modules.alerts.delivery_runner."
            "complete_alert_delivery_attempt",
            return_value=False,
        ):
            result = run_alert_delivery_batch(limit=1)

        self.assertEqual(result.transport_accepted, 0)
        self.assertEqual(result.completion_not_applied, 1)

    def test_database_completion_error_is_not_swallowed(self):
        with patch(
            "modules.alerts.delivery_runner."
            "get_due_alert_delivery_ids",
            return_value=(self.delivery_id,),
        ), patch(
            "modules.alerts.delivery_runner."
            "claim_alert_delivery",
            return_value=self.claim,
        ), patch(
            "modules.alerts.delivery_runner."
            "publish_alert_refresh",
            return_value=True,
        ), patch(
            "modules.alerts.delivery_runner."
            "complete_alert_delivery_attempt",
            side_effect=RuntimeError("synthetic database failure"),
        ):
            with self.assertRaises(RuntimeError):
                run_alert_delivery_batch(limit=1)

    def test_command_defaults_to_dry_run(self):
        output = io.StringIO()

        with patch(
            "modules.alerts.management.commands."
            "process_alert_deliveries."
            "get_due_alert_delivery_ids",
            return_value=(self.delivery_id,),
        ) as scan, patch(
            "modules.alerts.management.commands."
            "process_alert_deliveries."
            "run_alert_delivery_batch",
        ) as execute:
            call_command(
                "process_alert_deliveries",
                stdout=output,
            )

        scan.assert_called_once_with(limit=50)
        execute.assert_not_called()
        self.assertIn("DRY-RUN", output.getvalue())

    def test_command_execute_is_explicit(self):
        output = io.StringIO()

        class Result:
            scanned = 1
            claimed = 1
            transport_accepted = 1
            transport_failed = 0
            skipped = 0
            completion_not_applied = 0

        with patch(
            "modules.alerts.management.commands."
            "process_alert_deliveries."
            "run_alert_delivery_batch",
            return_value=Result(),
        ) as execute:
            call_command(
                "process_alert_deliveries",
                execute=True,
                limit=1,
                stdout=output,
            )

        execute.assert_called_once_with(limit=1)
        self.assertIn("EXECUTED:", output.getvalue())

    def test_invalid_limit_is_rejected(self):
        for limit in (0, 101):
            with self.subTest(limit=limit):
                with self.assertRaises(CommandError):
                    call_command(
                        "process_alert_deliveries",
                        limit=limit,
                        stdout=io.StringIO(),
                    )
