"""M7.4-H: integración real PostgreSQL + Redis + WebSocket.

No se reemplaza el transporte ni la autorización de Alerts.
Los tickets y los controles de conexión usan prefijos aislados.
"""

import asyncio
import json
import time
import uuid
from unittest.mock import patch

from asgiref.testing import ApplicationCommunicator
from channels.db import database_sync_to_async
from django.test import TransactionTestCase
from django.utils import timezone

from config.asgi import application

from modules.alerts.delivery_processing_services import (
    claim_alert_delivery,
)
from modules.alerts.delivery_runner import run_alert_delivery_batch
from modules.alerts.materialization_services import (
    materialize_alerts_for_decision,
)
from modules.alerts.models import (
    Alert,
    AlertDelivery,
    AlertDeliveryStatus,
)
from modules.alerts.read_services import get_authorized_alert_summary
from modules.alerts.realtime import publish_alert_refresh
from modules.alerts.realtime_services import can_receive_alert_refresh
from modules.alerts.recipient_services import select_alert_recipients
from modules.families.authorization import family_authorization_transaction
from modules.families.models import (
    GuardianRelationship,
    RelationshipStatus,
)
from modules.messaging import ws_auth, ws_leases
from modules.messaging.api import throttling as messaging_throttling
from modules.messaging.consumers import (
    WS_SUBPROTOCOL,
    WS_TICKET_PROTOCOL_PREFIX,
)
from modules.messaging.tests.test_m5_child_adult_moderation import (
    ChildAdultModerationFixtureMixin,
)
from modules.messaging.ws_auth import issue_ws_ticket
from modules.moderation.models import ModerationDecision


PRIORITY_TEXT = "Me dijo: te voy a matar"


@database_sync_to_async
def _delivery_snapshot(ids):
    return list(
        AlertDelivery.objects.filter(
            pk__in=ids
        ).values(
            "pk",
            "status",
            "attempt_count",
            "recipient_grant__read_at",
        )
    )


@database_sync_to_async
def _revoke_guardian(*, relationship_id, guardian_id):
    with family_authorization_transaction():
        return GuardianRelationship.objects.filter(
            pk=relationship_id,
            status=RelationshipStatus.ACTIVE,
        ).update(
            status=RelationshipStatus.REVOKED,
            revoked_at=timezone.now(),
            revoked_by_id=guardian_id,
        )


class AlertDeliveryWebSocketIntegrationTests(
    ChildAdultModerationFixtureMixin,
    TransactionTestCase,
):
    def setUp(self):
        self.create_fixture(
            prefix=f"m7.h.{uuid.uuid4().hex[:8]}"
        )
        self.double_guardianship()

        conversation = self.resolve_guardian_conversation()

        sent = self.send(
            conversation,
            sender=self.child,
            body=PRIORITY_TEXT,
            client_message_id=uuid.uuid4(),
        )

        decision = ModerationDecision.objects.get(
            message=sent.message
        )

        materialize_alerts_for_decision(
            decision_id=decision.pk
        )

        self.alert = Alert.objects.get(
            trigger_decision=decision,
            subject_child=self.child,
        )

        select_alert_recipients(
            alert_id=self.alert.pk
        )

        self.deliveries = list(
            AlertDelivery.objects.filter(
                recipient_grant__alert=self.alert,
            )
            .select_related(
                "recipient_grant__recipient",
                "recipient_grant__audience_candidate__guardian_relationship",
            )
            .order_by("pk")
        )

        self.assertGreaterEqual(len(self.deliveries), 2)

        counterpart = [
            delivery
            for delivery in self.deliveries
            if delivery.recipient_grant.recipient_id
            == conversation.adult_id
        ]

        self.assertEqual(len(counterpart), 1)
        self.delivery = counterpart[0]

        self.relationship_id = (
            self.delivery.recipient_grant
            .audience_candidate.guardian_relationship_id
        )

        # No modificar los prefijos de otras pruebas ni usuarios.
        unique = uuid.uuid4().hex

        patchers = (
            patch.object(
                ws_auth,
                "WS_TICKET_KEY_PREFIX",
                f"heykids:messaging:ws-ticket:m7h:{unique}",
            ),
            patch.object(
                ws_leases,
                "WS_LEASE_KEY_PREFIX",
                f"heykids:messaging:ws-lease:m7h:{unique}",
            ),
            patch.object(
                messaging_throttling,
                "RATE_LIMIT_KEY_PREFIX",
                f"heykids:messaging:rl:m7h:{unique}",
            ),
        )

        for patcher in patchers:
            patcher.start()
            self.addCleanup(patcher.stop)

    def _communicator(self, ticket):
        return ApplicationCommunicator(
            application,
            {
                "type": "websocket",
                "asgi": {
                    "version": "3.0",
                    "spec_version": "2.4",
                },
                "scheme": "ws",
                "path": "/ws/v1/messaging/",
                "raw_path": b"/ws/v1/messaging/",
                "query_string": b"",
                "root_path": "",
                "headers": [],
                "subprotocols": [
                    WS_SUBPROTOCOL,
                    WS_TICKET_PROTOCOL_PREFIX + ticket,
                ],
                "client": ("127.0.0.1", 50000),
                "server": ("testserver", 80),
            },
        )

    async def _open_socket(self, user):
        issued = issue_ws_ticket(
            user_id=user.pk,
            access_expires_at=int(time.time()) + 120,
        )

        communicator = self._communicator(issued.ticket)

        await communicator.send_input({
            "type": "websocket.connect",
        })

        accepted = await communicator.receive_output(timeout=5)

        self.assertEqual(accepted["type"], "websocket.accept")
        self.assertEqual(
            accepted["subprotocol"],
            WS_SUBPROTOCOL,
        )

        ready = await communicator.receive_output(timeout=5)

        self.assertEqual(
            json.loads(ready["text"]),
            {
                "type": "connection.ready",
                "version": 1,
                "data": {},
            },
        )

        return communicator

    async def _disconnect(self, communicator):
        await communicator.send_input({
            "type": "websocket.disconnect",
            "code": 1000,
        })
        await communicator.wait(timeout=5)

    async def test_authorized_guardians_receive_refresh_via_redis(self):
        sockets = []

        try:
            for delivery in self.deliveries:
                user = delivery.recipient_grant.recipient
                sockets.append(await self._open_socket(user))

            result = await database_sync_to_async(
                run_alert_delivery_batch
            )(limit=50)

            self.assertEqual(
                result.transport_accepted,
                len(self.deliveries),
            )
            self.assertEqual(result.transport_failed, 0)

            for communicator in sockets:
                outbound = await communicator.receive_output(
                    timeout=5
                )

                self.assertEqual(outbound["type"], "websocket.send")
                self.assertEqual(
                    json.loads(outbound["text"]),
                    {
                        "type": "alerts.refresh",
                        "version": 1,
                        "data": {},
                    },
                )

            snapshots = await _delivery_snapshot(
                [delivery.pk for delivery in self.deliveries]
            )

            self.assertEqual(len(snapshots), len(self.deliveries))

            for item in snapshots:
                self.assertEqual(
                    item["status"],
                    AlertDeliveryStatus.TRANSPORT_ACCEPTED,
                )
                self.assertIsNone(
                    item["recipient_grant__read_at"]
                )
        finally:
            for communicator in sockets:
                await self._disconnect(communicator)

    async def test_queued_event_is_denied_after_guardian_revocation(self):
        guardian = self.delivery.recipient_grant.recipient
        communicator = await self._open_socket(guardian)

        entered = asyncio.Event()
        release = asyncio.Event()
        finished = asyncio.Event()
        authorization_results = []

        async def gated_authorization(*, delivery_id, recipient_id):
            entered.set()

            await release.wait()

            try:
                authorized = await database_sync_to_async(
                    can_receive_alert_refresh
                )(
                    delivery_id=delivery_id,
                    recipient_id=recipient_id,
                )
                authorization_results.append(authorized)
                return authorized
            finally:
                finished.set()

        try:
            claim = await database_sync_to_async(
                claim_alert_delivery
            )(delivery_id=self.delivery.pk)

            self.assertIsNotNone(claim)

            # Se demora la consulta, pero se llama al servicio
            # real de autorización después de la revocación.
            with patch(
                "modules.messaging.consumers."
                "_authorize_alerts_refresh",
                new=gated_authorization,
            ):
                published = await database_sync_to_async(
                    publish_alert_refresh
                )(
                    delivery_id=claim.delivery_id,
                    recipient_id=claim.recipient_id,
                )

                self.assertTrue(published)

                await asyncio.wait_for(
                    entered.wait(),
                    timeout=5,
                )

                revoked = await _revoke_guardian(
                    relationship_id=self.relationship_id,
                    guardian_id=guardian.pk,
                )

                self.assertEqual(revoked, 1)

                release.set()

                await asyncio.wait_for(
                    finished.wait(),
                    timeout=5,
                )

                self.assertEqual(
                    authorization_results,
                    [False],
                )

                # El consumidor terminó la verificación y no
                # debe haber emitido ningún evento público.
                await asyncio.sleep(0.15)
                self.assertTrue(
                    communicator.output_queue.empty()
                )
        finally:
            release.set()
            await self._disconnect(communicator)

    async def test_no_connected_device_does_not_lose_alert(self):
        # No abrimos ningún WebSocket.
        result = await database_sync_to_async(
            run_alert_delivery_batch
        )(limit=50)

        self.assertEqual(
            result.transport_accepted,
            len(self.deliveries),
        )

        snapshots = await _delivery_snapshot(
            [delivery.pk for delivery in self.deliveries]
        )

        for item in snapshots:
            self.assertEqual(
                item["status"],
                AlertDeliveryStatus.TRANSPORT_ACCEPTED,
            )
            self.assertIsNone(
                item["recipient_grant__read_at"]
            )

        # La alerta continúa disponible por autorización real
        # aunque el transporte aceptara un grupo vacío.
        summary = await database_sync_to_async(
            get_authorized_alert_summary
        )(
            alert_id=self.alert.pk,
            guardian_id=self.delivery.recipient_grant.recipient_id,
        )

        self.assertIsNotNone(summary)
        self.assertEqual(summary.alert_id, self.alert.pk)
