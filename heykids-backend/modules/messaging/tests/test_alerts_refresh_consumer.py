"""M7.4-D2: integración del aviso Alerts con MessagingConsumer."""

import uuid
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from asgiref.sync import async_to_sync
from django.test import SimpleTestCase

from modules.alerts.realtime import INTERNAL_ALERTS_REFRESH
from modules.messaging.consumers import (
    MessagingConsumer,
    WS_CLOSE_SERVER_ERROR,
)


class AlertsRefreshConsumerTests(SimpleTestCase):

    def setUp(self):
        self.user_id = uuid.uuid4()
        self.delivery_id = str(uuid.uuid4())

        self.consumer = MessagingConsumer()
        self.consumer.messaging_user = SimpleNamespace(
            pk=self.user_id
        )
        self.consumer.send_json = AsyncMock()
        self.consumer.close = AsyncMock()

    def _event(self):
        return {
            "type": INTERNAL_ALERTS_REFRESH,
            "delivery_id": self.delivery_id,
        }

    def _dispatch(self, event):
        async_to_sync(
            self.consumer.internal_alerts_refresh
        )(event)

    def test_authorized_event_emits_minimal_refresh(self):
        with patch(
            "modules.messaging.consumers."
            "_authorize_alerts_refresh",
            new_callable=AsyncMock,
            return_value=True,
        ) as authorize:
            self._dispatch(self._event())

        authorize.assert_awaited_once_with(
            delivery_id=self.delivery_id,
            recipient_id=self.user_id,
        )

        self.consumer.send_json.assert_awaited_once_with({
            "type": "alerts.refresh",
            "version": 1,
            "data": {},
        })

        self.consumer.close.assert_not_awaited()

    def test_unauthorized_event_is_suppressed(self):
        with patch(
            "modules.messaging.consumers."
            "_authorize_alerts_refresh",
            new_callable=AsyncMock,
            return_value=False,
        ) as authorize:
            self._dispatch(self._event())

        authorize.assert_awaited_once()
        self.consumer.send_json.assert_not_awaited()
        self.consumer.close.assert_not_awaited()

    def test_malformed_events_never_reach_database(self):
        invalid_events = (
            None,
            {},
            {
                "type": INTERNAL_ALERTS_REFRESH,
                "delivery_id": "invalid",
            },
            {
                "type": INTERNAL_ALERTS_REFRESH,
                "delivery_id": self.delivery_id,
                "alert_id": str(uuid.uuid4()),
            },
            {
                "type": "internal.message_created",
                "delivery_id": self.delivery_id,
            },
            {
                "type": INTERNAL_ALERTS_REFRESH,
                "delivery_id": str(uuid.UUID(int=0)),
            },
        )

        with patch(
            "modules.messaging.consumers."
            "_authorize_alerts_refresh",
            new_callable=AsyncMock,
        ) as authorize:
            for event in invalid_events:
                with self.subTest(event=event):
                    self._dispatch(event)

        authorize.assert_not_awaited()
        self.consumer.send_json.assert_not_awaited()
        self.consumer.close.assert_not_awaited()

    def test_consumer_without_authenticated_user_is_denied(self):
        self.consumer.messaging_user = None

        with patch(
            "modules.messaging.consumers."
            "_authorize_alerts_refresh",
            new_callable=AsyncMock,
        ) as authorize:
            self._dispatch(self._event())

        authorize.assert_not_awaited()
        self.consumer.send_json.assert_not_awaited()

    def test_authorization_failure_closes_connection(self):
        with patch(
            "modules.messaging.consumers."
            "_authorize_alerts_refresh",
            new_callable=AsyncMock,
            side_effect=RuntimeError(
                "synthetic private error"
            ),
        ):
            self._dispatch(self._event())

        self.consumer.send_json.assert_not_awaited()
        self.consumer.close.assert_awaited_once_with(
            code=WS_CLOSE_SERVER_ERROR
        )
