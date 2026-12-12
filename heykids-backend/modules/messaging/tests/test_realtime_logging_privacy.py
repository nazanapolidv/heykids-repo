"""Regression tests for realtime logging privacy.

These tests use synthetic exceptions and an in-memory channel layer.
Neither PostgreSQL nor a live Redis instance is required.
"""

import logging
from contextlib import contextmanager
from unittest.mock import patch
from uuid import uuid4

from django.test import SimpleTestCase
from redis.exceptions import ConnectionError

from modules.alerts import realtime as alerts
from modules.messaging import realtime as messaging


class CaptureHandler(logging.Handler):

    def __init__(self):
        super().__init__()
        self.records = []
        self.formatted = []

        self.setFormatter(
            logging.Formatter("%(levelname)s %(message)s")
        )

    def emit(self, record):
        self.records.append(record)
        self.formatted.append(self.format(record))

    @property
    def text(self):
        return "\n".join(self.formatted)


@contextmanager
def capture_logs(logger):
    handler = CaptureHandler()

    try:
        with (
            patch.object(logger, "handlers", [handler]),
            patch.object(logger, "propagate", False),
            patch.object(logger, "level", logging.DEBUG),
            patch.object(logger, "disabled", False),
        ):
            yield handler
    finally:
        handler.close()


class SyntheticChannelLayer:

    def __init__(self, outer, inner, fail_on=()):
        self.outer = outer
        self.inner = inner
        self.fail_on = set(fail_on)
        self.calls = []

    async def group_send(self, group, event):
        self.calls.append((group, dict(event)))

        if len(self.calls) in self.fail_on:
            try:
                raise ValueError(self.inner)
            except ValueError as cause:
                raise ConnectionError(self.outer) from cause


class RealtimeLoggingPrivacyTests(SimpleTestCase):

    databases = set()

    def setUp(self):
        super().setUp()

        self.message_id = uuid4()
        self.conversation_id = uuid4()
        self.sender_id = uuid4()
        self.recipient_id = uuid4()
        self.delivery_id = uuid4()

        self.outer = "QA_OUTER_" + uuid4().hex
        self.inner = "QA_INNER_" + uuid4().hex

        self.arguments = {
            "message_id": self.message_id,
            "conversation_id": self.conversation_id,
            "sender_id": self.sender_id,
            "recipient_id": self.recipient_id,
        }

        event = {
            "type": messaging.INTERNAL_MESSAGE_CREATED,
            "message_id": str(self.message_id),
            "conversation_id": str(self.conversation_id),
        }

        self.expected_calls = [
            (
                messaging.messaging_user_group_name(user_id),
                dict(event),
            )
            for user_id in (self.sender_id, self.recipient_id)
        ]

    def make_layer(self, fail_on=()):
        return SyntheticChannelLayer(
            self.outer,
            self.inner,
            fail_on=fail_on,
        )

    def dispatch(self, layer, **overrides):
        with (
            patch.object(
                messaging, "get_channel_layer",
                return_value=layer,
            ),
            capture_logs(messaging.logger) as logs,
        ):
            result = messaging.dispatch_message_created(
                **{**self.arguments, **overrides}
            )

        return result, logs

    def publish_alert(self, layer):
        with (
            patch.object(
                alerts, "get_channel_layer",
                return_value=layer,
            ),
            capture_logs(alerts.logger) as logs,
        ):
            result = alerts.publish_alert_refresh(
                delivery_id=self.delivery_id,
                recipient_id=self.recipient_id,
            )

        return result, logs

    def assert_minimized_logs(
        self, logs, count, message, args, forbidden=()
    ):
        self.assertEqual(len(logs.records), count)

        expected = message % args

        for record in logs.records:
            self.assertEqual(record.levelno, logging.ERROR)

            self.assertIsNone(
                record.exc_info,
                "PRIVACY_REGRESSION: exc_info",
            )

            self.assertIsNone(
                record.exc_text,
                "PRIVACY_REGRESSION: exc_text",
            )

            self.assertIsNone(
                record.stack_info,
                "PRIVACY_REGRESSION: stack_info",
            )

            self.assertEqual(
                record.msg, message,
                "PRIVACY_REGRESSION: message template",
            )

            self.assertEqual(
                record.args, args,
                "PRIVACY_REGRESSION: log arguments",
            )

            self.assertEqual(
                record.getMessage(), expected,
                "PRIVACY_REGRESSION: formatted message",
            )

        self.assertEqual(
            logs.formatted,
            ["ERROR " + expected] * count,
            "PRIVACY_REGRESSION: formatted records",
        )

        for marker in (
            self.outer,
            self.inner,
            "Traceback",
            *forbidden,
        ):
            self.assertNotIn(
                marker, logs.text,
                "PRIVACY_REGRESSION: forbidden metadata",
            )

    def assert_safe_messaging_failure(self, logs, count=1):
        self.assert_minimized_logs(
            logs,
            count,
            "Falló realtime dispatch. "
            "message_id=%s error_type=%s",
            (self.message_id, "ConnectionError"),
            forbidden=(
                str(self.conversation_id),
                str(self.sender_id),
                str(self.recipient_id),
            ),
        )

    def test_successful_fanout(self):
        layer = self.make_layer()
        result, logs = self.dispatch(layer)

        self.assertIs(result, True)
        self.assertEqual(layer.calls, self.expected_calls)
        self.assertFalse(logs.records)

    def test_first_destination_failure(self):
        layer = self.make_layer({1})
        result, logs = self.dispatch(layer)

        self.assertIs(result, False)
        self.assertEqual(layer.calls, self.expected_calls)
        self.assert_safe_messaging_failure(logs)

    def test_second_destination_failure(self):
        layer = self.make_layer({2})
        result, logs = self.dispatch(layer)

        self.assertIs(result, False)
        self.assertEqual(layer.calls, self.expected_calls)
        self.assert_safe_messaging_failure(logs)

    def test_all_destinations_fail(self):
        layer = self.make_layer({1, 2})
        result, logs = self.dispatch(layer)

        self.assertIs(result, False)
        self.assertEqual(layer.calls, self.expected_calls)
        self.assert_safe_messaging_failure(logs, count=2)

    def test_missing_channel_layer(self):
        result, logs = self.dispatch(None)

        self.assertIs(result, False)

        self.assert_minimized_logs(
            logs,
            1,
            "Messaging realtime sin Channel Layer. "
            "message_id=%s",
            (self.message_id,),
            forbidden=(
                str(self.conversation_id),
                str(self.sender_id),
                str(self.recipient_id),
            ),
        )

    def test_duplicate_destination_success(self):
        layer = self.make_layer()

        result, logs = self.dispatch(
            layer, recipient_id=self.sender_id
        )

        self.assertIs(result, True)
        self.assertEqual(layer.calls, self.expected_calls[:1])
        self.assertFalse(logs.records)

    def test_duplicate_destination_failure(self):
        layer = self.make_layer({1})

        result, logs = self.dispatch(
            layer, recipient_id=self.sender_id
        )

        self.assertIs(result, False)
        self.assertEqual(layer.calls, self.expected_calls[:1])
        self.assert_safe_messaging_failure(logs)

    def test_alerts_failure_privacy(self):
        layer = self.make_layer({1})
        result, logs = self.publish_alert(layer)

        self.assertIs(result, False)

        self.assertEqual(
            layer.calls,
            [
                (
                    self.expected_calls[1][0],
                    {
                        "type": alerts.INTERNAL_ALERTS_REFRESH,
                        "delivery_id": str(self.delivery_id),
                    },
                )
            ],
        )

        self.assert_minimized_logs(
            logs,
            1,
            "Falló publicación de aviso Alerts. "
            "delivery_id=%s error_type=%s",
            (self.delivery_id, "ConnectionError"),
            forbidden=(str(self.recipient_id),),
        )

    def test_alerts_success(self):
        layer = self.make_layer()
        result, logs = self.publish_alert(layer)

        self.assertIs(result, True)

        self.assertEqual(
            layer.calls,
            [
                (
                    self.expected_calls[1][0],
                    {
                        "type": alerts.INTERNAL_ALERTS_REFRESH,
                        "delivery_id": str(self.delivery_id),
                    },
                )
            ],
        )

        self.assertFalse(logs.records)

    def test_alerts_missing_channel_layer(self):
        result, logs = self.publish_alert(None)

        self.assertIs(result, False)

        self.assert_minimized_logs(
            logs,
            1,
            "Alert realtime sin Channel Layer. delivery_id=%s",
            (self.delivery_id,),
            forbidden=(str(self.recipient_id),),
        )

    def test_alerts_invalid_identifier(self):
        with (
            patch.object(alerts, "get_channel_layer") as getter,
            capture_logs(alerts.logger) as logs,
        ):
            result = alerts.publish_alert_refresh(
                delivery_id=None,
                recipient_id=self.recipient_id,
            )

        self.assertIs(result, False)
        getter.assert_not_called()
        self.assertFalse(logs.records)
