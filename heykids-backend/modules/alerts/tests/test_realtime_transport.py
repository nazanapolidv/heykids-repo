"""M7.4-D: contrato técnico de publicación en Channels."""

import uuid
from unittest.mock import patch

from django.test import SimpleTestCase

from modules.alerts.realtime import (
    INTERNAL_ALERTS_REFRESH,
    publish_alert_refresh,
)
from modules.messaging.realtime import (
    messaging_user_group_name,
)


class AlertRealtimeTransportTests(SimpleTestCase):

    def test_event_contains_only_technical_delivery_id(self):
        recorded = []

        class FakeLayer:
            async def group_send(self, group, event):
                recorded.append((group, event))

        delivery_id = uuid.uuid4()
        recipient_id = uuid.uuid4()

        with patch(
            "modules.alerts.realtime.get_channel_layer",
            return_value=FakeLayer(),
        ):
            result = publish_alert_refresh(
                delivery_id=delivery_id,
                recipient_id=recipient_id,
            )

        self.assertTrue(result)
        self.assertEqual(len(recorded), 1)

        group, event = recorded[0]

        self.assertEqual(
            group,
            messaging_user_group_name(recipient_id),
        )
        self.assertEqual(
            event,
            {
                "type": INTERNAL_ALERTS_REFRESH,
                "delivery_id": str(delivery_id),
            },
        )

    def test_missing_channel_layer_returns_false(self):
        with patch(
            "modules.alerts.realtime.get_channel_layer",
            return_value=None,
        ), patch("modules.alerts.realtime.logger"):
            result = publish_alert_refresh(
                delivery_id=uuid.uuid4(),
                recipient_id=uuid.uuid4(),
            )

        self.assertFalse(result)

    def test_transport_failure_returns_false(self):
        class FailingLayer:
            async def group_send(self, group, event):
                raise RuntimeError("synthetic transport failure")

        with patch(
            "modules.alerts.realtime.get_channel_layer",
            return_value=FailingLayer(),
        ), patch("modules.alerts.realtime.logger") as logger:
            result = publish_alert_refresh(
                delivery_id=uuid.uuid4(),
                recipient_id=uuid.uuid4(),
            )

        self.assertFalse(result)
        self.assertTrue(logger.error.called)
        self.assertNotIn(
            "synthetic transport failure",
            str(logger.error.call_args_list),
        )
