import json
import time
from unittest.mock import AsyncMock, patch
from uuid import uuid4

from django.conf import settings
from django.test import (
    TransactionTestCase,
    override_settings,
)

from asgiref.testing import (
    ApplicationCommunicator,
)

from redis import Redis

from config.asgi import application

from modules.accounts.models import User
from modules.messaging import ws_auth
from modules.messaging.consumers import (
    WS_CLOSE_AUTH_INVALID,
    WS_CLOSE_NOT_ALLOWED,
    WS_CLOSE_PROTOCOL_VIOLATION,
    WS_SUBPROTOCOL,
    WS_TICKET_PROTOCOL_PREFIX,
)
from modules.messaging.ws_auth import (
    issue_ws_ticket,
)


@override_settings(
    MESSAGING_WS_ALLOWED_ORIGINS=(
        "http://localhost:5173",
    )
)
class MessagingWebSocketAuthTests(
    TransactionTestCase
):
    def setUp(self):
        self.child = User.objects.create_child(
            alias="m4.ws.consumer.child"
        )

        self.prefix = (
            "heykids:messaging:ws-ticket:"
            f"consumer-test:{uuid4().hex}"
        )

        patcher = patch.object(
            ws_auth,
            "WS_TICKET_KEY_PREFIX",
            self.prefix,
        )
        patcher.start()
        self.addCleanup(
            patcher.stop
        )

        self.redis = Redis.from_url(
            settings.MESSAGING_WS_REDIS_URL,
            socket_connect_timeout=1,
            socket_timeout=1,
            decode_responses=True,
        )

        self.assertTrue(
            self.redis.ping()
        )

        self.addCleanup(
            self._cleanup_redis
        )
        self.addCleanup(
            self.redis.close
        )

    def _cleanup_redis(self):
        keys = list(
            self.redis.scan_iter(
                match=f"{self.prefix}:*"
            )
        )

        if keys:
            self.redis.delete(*keys)

    def _issue_ticket(
        self,
        *,
        remaining_seconds=120,
    ):
        return issue_ws_ticket(
            user_id=self.child.pk,
            access_expires_at=(
                int(time.time())
                + remaining_seconds
            ),
        )

    def _communicator(
        self,
        *,
        ticket=None,
        origin=None,
        protocols=None,
    ):
        headers = []

        if origin is not None:
            headers.append(
                (
                    b"origin",
                    origin.encode("ascii"),
                )
            )

        if protocols is None:
            protocols = [
                WS_SUBPROTOCOL,
            ]

            if ticket is not None:
                protocols.append(
                    WS_TICKET_PROTOCOL_PREFIX
                    + ticket
                )

        scope = {
            "type": "websocket",
            "asgi": {
                "version": "3.0",
                "spec_version": "2.4",
            },
            "scheme": "ws",
            "path": "/ws/v1/messaging/",
            "raw_path": (
                b"/ws/v1/messaging/"
            ),
            "query_string": b"",
            "root_path": "",
            "headers": headers,
            "subprotocols": protocols,
            "client": (
                "127.0.0.1",
                50000,
            ),
            "server": (
                "testserver",
                80,
            ),
        }

        return ApplicationCommunicator(
            application,
            scope,
        )

    async def _connect(
        self,
        communicator,
    ):
        await communicator.send_input({
            "type": "websocket.connect",
        })

        return await (
            communicator.receive_output(
                timeout=3
            )
        )

    async def _disconnect(
        self,
        communicator,
    ):
        await communicator.send_input({
            "type": "websocket.disconnect",
            "code": 1000,
        })

        await communicator.wait(
            timeout=3
        )

    async def test_ws_001_native_without_origin_connects(
        self,
    ):
        issued = self._issue_ticket()

        communicator = self._communicator(
            ticket=issued.ticket
        )

        accepted = await self._connect(
            communicator
        )

        self.assertEqual(
            accepted["type"],
            "websocket.accept",
        )
        self.assertEqual(
            accepted["subprotocol"],
            WS_SUBPROTOCOL,
        )

        ready = await (
            communicator.receive_output(
                timeout=3
            )
        )

        self.assertEqual(
            ready["type"],
            "websocket.send",
        )
        self.assertEqual(
            json.loads(ready["text"]),
            {
                "type": "connection.ready",
                "version": 1,
                "data": {},
            },
        )

        await self._disconnect(
            communicator
        )

    async def test_ws_002_trusted_browser_origin_connects(
        self,
    ):
        issued = self._issue_ticket()

        communicator = self._communicator(
            ticket=issued.ticket,
            origin="http://localhost:5173",
        )

        accepted = await self._connect(
            communicator
        )

        self.assertEqual(
            accepted["type"],
            "websocket.accept",
        )

        await communicator.receive_output(
            timeout=3
        )

        await self._disconnect(
            communicator
        )

    async def test_ws_003_untrusted_origin_does_not_consume_ticket(
        self,
    ):
        issued = self._issue_ticket()

        rejected = self._communicator(
            ticket=issued.ticket,
            origin="https://evil.example",
        )

        closed = await self._connect(
            rejected
        )

        self.assertEqual(
            closed,
            {
                "type": "websocket.close",
                "code": WS_CLOSE_NOT_ALLOWED,
            },
        )

        await rejected.wait(
            timeout=3
        )

        # El mismo ticket debe seguir siendo utilizable:
        # Origin se valida antes del GETDEL.
        valid = self._communicator(
            ticket=issued.ticket,
        )

        accepted = await self._connect(
            valid
        )

        self.assertEqual(
            accepted["type"],
            "websocket.accept",
        )

        await valid.receive_output(
            timeout=3
        )

        await self._disconnect(
            valid
        )

    async def test_ws_004_missing_ticket_is_rejected(
        self,
    ):
        communicator = self._communicator()

        closed = await self._connect(
            communicator
        )

        self.assertEqual(
            closed,
            {
                "type": "websocket.close",
                "code": WS_CLOSE_AUTH_INVALID,
            },
        )

        await communicator.wait(
            timeout=3
        )

    async def test_ws_005_ticket_is_single_use_at_handshake(
        self,
    ):
        issued = self._issue_ticket()

        first = self._communicator(
            ticket=issued.ticket
        )

        accepted = await self._connect(
            first
        )

        self.assertEqual(
            accepted["type"],
            "websocket.accept",
        )

        await first.receive_output(
            timeout=3
        )

        await self._disconnect(first)

        second = self._communicator(
            ticket=issued.ticket
        )

        closed = await self._connect(
            second
        )

        self.assertEqual(
            closed,
            {
                "type": "websocket.close",
                "code": WS_CLOSE_AUTH_INVALID,
            },
        )

        await second.wait(
            timeout=3
        )

    async def test_ws_006_client_application_frame_closes_4400(
        self,
    ):
        issued = self._issue_ticket()

        communicator = self._communicator(
            ticket=issued.ticket
        )

        accepted = await self._connect(
            communicator
        )

        self.assertEqual(
            accepted["type"],
            "websocket.accept",
        )

        await communicator.receive_output(
            timeout=3
        )

        await communicator.send_input({
            "type": "websocket.receive",
            "text": "{}",
        })

        closed = await (
            communicator.receive_output(
                timeout=3
            )
        )

        self.assertEqual(
            closed,
            {
                "type": "websocket.close",
                "code": (
                    WS_CLOSE_PROTOCOL_VIOLATION
                ),
            },
        )

        await communicator.send_input({
            "type": "websocket.disconnect",
            "code": (
                WS_CLOSE_PROTOCOL_VIOLATION
            ),
        })

        await communicator.wait(
            timeout=3
        )

    async def test_ws_007_access_deadline_closes_4401(
        self,
    ):
        issued = self._issue_ticket(
            remaining_seconds=2
        )

        communicator = self._communicator(
            ticket=issued.ticket
        )

        accepted = await self._connect(
            communicator
        )

        self.assertEqual(
            accepted["type"],
            "websocket.accept",
        )

        await communicator.receive_output(
            timeout=3
        )

        closed = await (
            communicator.receive_output(
                timeout=3
            )
        )

        self.assertEqual(
            closed,
            {
                "type": "websocket.close",
                "code": WS_CLOSE_AUTH_INVALID,
            },
        )

        await communicator.send_input({
            "type": "websocket.disconnect",
            "code": WS_CLOSE_AUTH_INVALID,
        })

        await communicator.wait(
            timeout=3
        )

    async def test_ws_008_group_add_failure_closes_1013_and_consumes_ticket(
        self,
    ):
        issued = self._issue_ticket()

        communicator = self._communicator(
            ticket=issued.ticket
        )

        with patch(
            "channels_redis.core."
            "RedisChannelLayer.group_add",
            new=AsyncMock(
                side_effect=RuntimeError(
                    "channel layer unavailable"
                )
            ),
        ):
            closed = await self._connect(
                communicator
            )

        self.assertEqual(
            closed,
            {
                "type": "websocket.close",
                "code": 1013,
            },
        )

        await communicator.wait(
            timeout=3
        )

        # El ticket ya fue consumido antes de intentar
        # registrar el group. Nunca puede reutilizarse.
        retry = self._communicator(
            ticket=issued.ticket
        )

        rejected = await self._connect(
            retry
        )

        self.assertEqual(
            rejected,
            {
                "type": "websocket.close",
                "code": WS_CLOSE_AUTH_INVALID,
            },
        )

        await retry.wait(
            timeout=3
        )

    async def test_ws_009_duplicate_origin_is_rejected_before_ticket_consume(
        self,
    ):
        issued = self._issue_ticket()

        communicator = self._communicator(
            ticket=issued.ticket
        )

        communicator.scope["headers"] = [
            (
                b"origin",
                b"http://localhost:5173",
            ),
            (
                b"origin",
                b"http://localhost:5173",
            ),
        ]

        closed = await self._connect(
            communicator
        )

        self.assertEqual(
            closed,
            {
                "type": "websocket.close",
                "code": WS_CLOSE_NOT_ALLOWED,
            },
        )

        await communicator.wait(
            timeout=3
        )

        # Origin inválido debe fallar antes de GETDEL.
        retry = self._communicator(
            ticket=issued.ticket
        )

        accepted = await self._connect(
            retry
        )

        self.assertEqual(
            accepted["type"],
            "websocket.accept",
        )

        await retry.receive_output(
            timeout=3
        )

        await self._disconnect(
            retry
        )

    async def test_ws_010_invalid_subprotocol_does_not_consume_ticket(
        self,
    ):
        issued = self._issue_ticket()

        invalid = self._communicator(
            protocols=[
                WS_SUBPROTOCOL,
                WS_TICKET_PROTOCOL_PREFIX
                + issued.ticket,
                "unexpected.protocol",
            ],
        )

        closed = await self._connect(
            invalid
        )

        self.assertEqual(
            closed,
            {
                "type": "websocket.close",
                "code": WS_CLOSE_AUTH_INVALID,
            },
        )

        await invalid.wait(
            timeout=3
        )

        # La negociación falló antes del consumo.
        valid = self._communicator(
            ticket=issued.ticket
        )

        accepted = await self._connect(
            valid
        )

        self.assertEqual(
            accepted["type"],
            "websocket.accept",
        )

        await valid.receive_output(
            timeout=3
        )

        await self._disconnect(
            valid
        )
