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

from channels.db import database_sync_to_async

from redis import Redis

from config.asgi import application

from modules.accounts.models import User
from modules.messaging import (
    consumers as messaging_consumers,
    ws_auth,
    ws_continuity,
    ws_leases,
)
from modules.messaging.api import (
    throttling as messaging_throttling,
)
from modules.messaging.consumers import (
    WS_CLOSE_AUTH_INVALID,
    WS_CLOSE_NOT_ALLOWED,
    WS_CLOSE_PROTOCOL_VIOLATION,
    WS_CLOSE_RATE_LIMITED,
    WS_CLOSE_SERVICE_UNAVAILABLE,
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

        self.lease_prefix = (
            "heykids:messaging:ws-lease:"
            f"consumer-test:{uuid4().hex}"
        )

        self.handshake_prefix = (
            "heykids:messaging:rl:"
            f"consumer-test:{uuid4().hex}"
        )

        self.continuity_epoch_key = (
            "heykids:messaging:ws-continuity:"
            f"consumer-test:{uuid4().hex}:epoch"
        )

        patchers = (
            patch.object(
                ws_auth,
                "WS_TICKET_KEY_PREFIX",
                self.prefix,
            ),
            patch.object(
                ws_leases,
                "WS_LEASE_KEY_PREFIX",
                self.lease_prefix,
            ),
            patch.object(
                messaging_throttling,
                "RATE_LIMIT_KEY_PREFIX",
                self.handshake_prefix,
            ),
            patch.object(
                ws_continuity,
                "WS_CONTINUITY_EPOCH_KEY",
                self.continuity_epoch_key,
            ),
        )

        for patcher in patchers:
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

        self.channel_redis = Redis.from_url(
            settings.CHANNEL_LAYER_REDIS_URL,
            socket_connect_timeout=1,
            socket_timeout=1,
            decode_responses=True,
        )

        self.assertTrue(
            self.channel_redis.ping()
        )

        # unittest ejecuta cleanups en LIFO:
        # primero eliminamos el epoch y luego cerramos el client.
        self.addCleanup(
            self.channel_redis.close
        )
        self.addCleanup(
            self._cleanup_channel_redis
        )

    def _cleanup_channel_redis(self):
        self.channel_redis.delete(
            self.continuity_epoch_key
        )

    def _cleanup_redis(self):
        keys = []

        for prefix in (
            self.prefix,
            self.lease_prefix,
            self.handshake_prefix,
        ):
            keys.extend(
                self.redis.scan_iter(
                    match=f"{prefix}:*"
                )
            )

        if keys:
            self.redis.delete(*keys)

    def _issue_ticket(
        self,
        *,
        remaining_seconds=120,
        user=None,
    ):
        ticket_user = user or self.child

        return issue_ws_ticket(
            user_id=ticket_user.pk,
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
        client_host="127.0.0.1",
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
                client_host,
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

    @override_settings(
        MESSAGING_WS_ALLOWED_ORIGINS=(
            "http://localhost:5173",
            "https://api.android-test.example",
        )
    )
    async def test_ws_002b_additional_allowed_origin_connects(self):
        """Un Origin adicional explícito permite el handshake."""
        issued = self._issue_ticket()

        communicator = self._communicator(
            ticket=issued.ticket,
            origin="https://api.android-test.example",
        )

        accepted = await self._connect(communicator)

        self.assertEqual(
            accepted["type"],
            "websocket.accept",
        )
        self.assertEqual(
            accepted["subprotocol"],
            WS_SUBPROTOCOL,
        )

        ready = await communicator.receive_output(
            timeout=3
        )

        self.assertEqual(
            ready["type"],
            "websocket.send",
        )
        self.assertEqual(
            json.loads(ready["text"])["type"],
            "connection.ready",
        )

        await self._disconnect(communicator)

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

    async def test_ws_011_five_child_sockets_connect_and_sixth_is_4429(
        self,
    ):
        sockets = []

        for _ in range(5):
            issued = self._issue_ticket()

            socket = self._communicator(
                ticket=issued.ticket
            )

            accepted = await self._connect(
                socket
            )

            self.assertEqual(
                accepted["type"],
                "websocket.accept",
            )

            await socket.receive_output(
                timeout=3
            )

            sockets.append(socket)

        sixth_ticket = self._issue_ticket()

        sixth = self._communicator(
            ticket=sixth_ticket.ticket
        )

        rejected = await self._connect(
            sixth
        )

        self.assertEqual(
            rejected,
            {
                "type": "websocket.close",
                "code": WS_CLOSE_RATE_LIMITED,
            },
        )

        await sixth.wait(
            timeout=3
        )

        # El ticket fue consumido antes de lease admission.
        retry = self._communicator(
            ticket=sixth_ticket.ticket
        )

        second_rejection = await self._connect(
            retry
        )

        self.assertEqual(
            second_rejection,
            {
                "type": "websocket.close",
                "code": WS_CLOSE_AUTH_INVALID,
            },
        )

        await retry.wait(
            timeout=3
        )

        for socket in sockets:
            await self._disconnect(
                socket
            )

    async def test_ws_012_disconnect_releases_child_capacity(
        self,
    ):
        with patch.object(
            ws_leases,
            "WS_LEASE_USER_LIMIT",
            1,
        ):
            first = self._communicator(
                ticket=(
                    self._issue_ticket().ticket
                )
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

            blocked = self._communicator(
                ticket=(
                    self._issue_ticket().ticket
                )
            )

            rejected = await self._connect(
                blocked
            )

            self.assertEqual(
                rejected,
                {
                    "type": "websocket.close",
                    "code": WS_CLOSE_RATE_LIMITED,
                },
            )

            await blocked.wait(
                timeout=3
            )

            await self._disconnect(
                first
            )

            replacement = self._communicator(
                ticket=(
                    self._issue_ticket().ticket
                )
            )

            accepted_again = await self._connect(
                replacement
            )

            self.assertEqual(
                accepted_again["type"],
                "websocket.accept",
            )

            await replacement.receive_output(
                timeout=3
            )

            await self._disconnect(
                replacement
            )

    async def test_ws_013_group_add_failure_releases_lease(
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
                    "channel unavailable"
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
                "code": WS_CLOSE_SERVICE_UNAVAILABLE,
            },
        )

        await communicator.wait(
            timeout=3
        )

        lease_keys = list(
            self.redis.scan_iter(
                match=f"{self.lease_prefix}:*"
            )
        )

        self.assertEqual(
            lease_keys,
            [],
        )

    async def test_ws_014_network_origin_capacity_returns_4429(
        self,
    ):
        child_b = await database_sync_to_async(
            User.objects.create_child
        )(
            alias=(
                "m4.ws.consumer.origin.b"
            )
        )

        child_c = await database_sync_to_async(
            User.objects.create_child
        )(
            alias=(
                "m4.ws.consumer.origin.c"
            )
        )

        sockets = []

        with patch.object(
            ws_leases,
            "WS_LEASE_ORIGIN_LIMIT",
            2,
        ):
            for child in (
                self.child,
                child_b,
            ):
                socket = self._communicator(
                    ticket=(
                        self._issue_ticket(
                            user=child
                        ).ticket
                    ),
                    client_host="198.51.100.40",
                )

                accepted = await self._connect(
                    socket
                )

                self.assertEqual(
                    accepted["type"],
                    "websocket.accept",
                )

                await socket.receive_output(
                    timeout=3
                )

                sockets.append(socket)

            third = self._communicator(
                ticket=(
                    self._issue_ticket(
                        user=child_c
                    ).ticket
                ),
                client_host="198.51.100.40",
            )

            rejected = await self._connect(
                third
            )

            self.assertEqual(
                rejected,
                {
                    "type": "websocket.close",
                    "code": WS_CLOSE_RATE_LIMITED,
                },
            )

            await third.wait(
                timeout=3
            )

        for socket in sockets:
            await self._disconnect(
                socket
            )

    async def test_ws_015_handshake_rate_limit_is_per_network_origin_and_does_not_consume_ticket(
        self,
    ):
        network_origin = "198.51.100.70"

        with patch.object(
            messaging_throttling,
            "WS_HANDSHAKE_ORIGIN_POLICY",
            (2, 60000),
        ):
            # Dos handshakes inválidos consumen la cuota
            # anti-abuso, pero no requieren User.
            for _ in range(2):
                invalid = self._communicator(
                    client_host=network_origin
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

            issued = self._issue_ticket()

            limited = self._communicator(
                ticket=issued.ticket,
                client_host=network_origin,
            )

            closed = await self._connect(
                limited
            )

            self.assertEqual(
                closed,
                {
                    "type": "websocket.close",
                    "code": WS_CLOSE_RATE_LIMITED,
                },
            )

            await limited.wait(
                timeout=3
            )

            # La cuota se evalúa antes del GETDEL.
            # El mismo ticket debe funcionar desde otro origen.
            retry = self._communicator(
                ticket=issued.ticket,
                client_host="198.51.100.71",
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

    async def test_ws_016_handshake_rate_redis_failure_is_1013_and_preserves_ticket(
        self,
    ):
        unavailable = Redis.from_url(
            "redis://127.0.0.1:1/0",
            socket_connect_timeout=0.2,
            socket_timeout=0.2,
            decode_responses=True,
        )

        issued = self._issue_ticket()

        try:
            with patch.object(
                messaging_throttling,
                "_redis_client",
                return_value=unavailable,
            ):
                failed = self._communicator(
                    ticket=issued.ticket,
                    client_host="203.0.113.90",
                )

                closed = await self._connect(
                    failed
                )

                self.assertEqual(
                    closed,
                    {
                        "type": "websocket.close",
                        "code": WS_CLOSE_SERVICE_UNAVAILABLE,
                    },
                )

                await failed.wait(
                    timeout=3
                )

            # Redis vuelve: como el rate limiter falló antes
            # del GETDEL, el ticket continúa one-shot disponible.
            retry = self._communicator(
                ticket=issued.ticket,
                client_host="203.0.113.90",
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
        finally:
            unavailable.close()

    async def test_ws_017_health_loop_renews_lease_beyond_original_ttl(
        self,
    ):
        with (
            patch.object(
                messaging_consumers,
                "WS_CONNECTION_HEALTH_INTERVAL_SECONDS",
                0.05,
            ),
            patch.object(
                ws_leases,
                "WS_LEASE_TTL_MS",
                300,
            ),
        ):
            socket = self._communicator(
                ticket=self._issue_ticket().ticket
            )

            accepted = await self._connect(
                socket
            )

            self.assertEqual(
                accepted["type"],
                "websocket.accept",
            )

            await socket.receive_output(
                timeout=3
            )

            initial_keys = list(
                self.redis.scan_iter(
                    match=f"{self.lease_prefix}:*"
                )
            )

            self.assertEqual(
                len(initial_keys),
                2,
            )

            # Superamos ampliamente el TTL original.
            await messaging_consumers.asyncio.sleep(
                0.70
            )

            live_keys = list(
                self.redis.scan_iter(
                    match=f"{self.lease_prefix}:*"
                )
            )

            self.assertEqual(
                len(live_keys),
                2,
            )

            for key in live_keys:
                self.assertEqual(
                    self.redis.zcard(key),
                    1,
                )

            await self._disconnect(
                socket
            )

    async def test_ws_018_missing_half_lease_closes_1013(
        self,
    ):
        with patch.object(
            messaging_consumers,
            "WS_CONNECTION_HEALTH_INTERVAL_SECONDS",
            0.05,
        ):
            socket = self._communicator(
                ticket=self._issue_ticket().ticket
            )

            accepted = await self._connect(
                socket
            )

            self.assertEqual(
                accepted["type"],
                "websocket.accept",
            )

            await socket.receive_output(
                timeout=3
            )

            lease_keys = list(
                self.redis.scan_iter(
                    match=f"{self.lease_prefix}:*"
                )
            )

            self.assertEqual(
                len(lease_keys),
                2,
            )

            self.redis.delete(
                lease_keys[0]
            )

            closed = await socket.receive_output(
                timeout=2
            )

            self.assertEqual(
                closed,
                {
                    "type": "websocket.close",
                    "code": (
                        WS_CLOSE_SERVICE_UNAVAILABLE
                    ),
                },
            )

            await self._disconnect(
                socket
            )

            remaining = list(
                self.redis.scan_iter(
                    match=f"{self.lease_prefix}:*"
                )
            )

            self.assertEqual(
                remaining,
                [],
            )

    async def test_ws_019_lease_renewal_redis_failure_closes_1013(
        self,
    ):
        unavailable = Redis.from_url(
            "redis://127.0.0.1:1/0",
            socket_connect_timeout=0.2,
            socket_timeout=0.2,
            decode_responses=True,
        )

        try:
            with patch.object(
                messaging_consumers,
                "WS_CONNECTION_HEALTH_INTERVAL_SECONDS",
                0.05,
            ):
                socket = self._communicator(
                    ticket=(
                        self._issue_ticket().ticket
                    )
                )

                accepted = await self._connect(
                    socket
                )

                self.assertEqual(
                    accepted["type"],
                    "websocket.accept",
                )

                await socket.receive_output(
                    timeout=3
                )

                with patch.object(
                    ws_leases,
                    "_redis_client",
                    return_value=unavailable,
                ):
                    closed = (
                        await socket.receive_output(
                            timeout=2
                        )
                    )

                self.assertEqual(
                    closed,
                    {
                        "type": "websocket.close",
                        "code": (
                            WS_CLOSE_SERVICE_UNAVAILABLE
                        ),
                    },
                )

                # Redis vuelve antes del cleanup best-effort.
                await self._disconnect(
                    socket
                )
        finally:
            unavailable.close()

    async def test_ws_020_disconnect_cancels_connection_health_task(
        self,
    ):
        renew_mock = AsyncMock(
            return_value=True
        )

        with (
            patch.object(
                messaging_consumers,
                "WS_CONNECTION_HEALTH_INTERVAL_SECONDS",
                0.05,
            ),
            patch.object(
                messaging_consumers,
                "_renew_connection_lease",
                renew_mock,
            ),
        ):
            socket = self._communicator(
                ticket=self._issue_ticket().ticket
            )

            accepted = await self._connect(
                socket
            )

            self.assertEqual(
                accepted["type"],
                "websocket.accept",
            )

            await socket.receive_output(
                timeout=3
            )

            await messaging_consumers.asyncio.sleep(
                0.13
            )

            self.assertGreaterEqual(
                renew_mock.await_count,
                1,
            )

            await self._disconnect(
                socket
            )

            calls_after_disconnect = (
                renew_mock.await_count
            )

            await messaging_consumers.asyncio.sleep(
                0.13
            )

            self.assertEqual(
                renew_mock.await_count,
                calls_after_disconnect,
            )

    async def test_ws_021_frame_at_16_kib_remains_protocol_violation(
        self,
    ):
        socket = self._communicator(
            ticket=self._issue_ticket().ticket
        )

        accepted = await self._connect(
            socket
        )

        self.assertEqual(
            accepted["type"],
            "websocket.accept",
        )

        await socket.receive_output(
            timeout=3
        )

        await socket.send_input({
            "type": "websocket.receive",
            "text": (
                "x"
                * messaging_consumers
                .WS_MAX_INBOUND_FRAME_BYTES
            ),
        })

        closed = await socket.receive_output(
            timeout=3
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

        await self._disconnect(
            socket
        )

    async def test_ws_022_frame_limit_counts_utf8_bytes_and_closes_1009(
        self,
    ):
        socket = self._communicator(
            ticket=self._issue_ticket().ticket
        )

        accepted = await self._connect(
            socket
        )

        self.assertEqual(
            accepted["type"],
            "websocket.accept",
        )

        await socket.receive_output(
            timeout=3
        )

        # 8193 caracteres, pero 16386 bytes UTF-8.
        oversized = "é" * 8193

        self.assertGreater(
            len(
                oversized.encode("utf-8")
            ),
            messaging_consumers
            .WS_MAX_INBOUND_FRAME_BYTES,
        )

        await socket.send_input({
            "type": "websocket.receive",
            "text": oversized,
        })

        closed = await socket.receive_output(
            timeout=3
        )

        self.assertEqual(
            closed,
            {
                "type": "websocket.close",
                "code": (
                    messaging_consumers
                    .WS_CLOSE_MESSAGE_TOO_BIG
                ),
            },
        )

        await self._disconnect(
            socket
        )

    async def test_ws_023_missing_continuity_epoch_closes_1013_without_recreating(
        self,
    ):
        with patch.object(
            messaging_consumers,
            "WS_CONNECTION_HEALTH_INTERVAL_SECONDS",
            0.05,
        ):
            socket = self._communicator(
                ticket=self._issue_ticket().ticket
            )

            accepted = await self._connect(
                socket
            )

            self.assertEqual(
                accepted["type"],
                "websocket.accept",
            )

            await socket.receive_output(
                timeout=3
            )

            self.assertIsNotNone(
                self.channel_redis.get(
                    self.continuity_epoch_key
                )
            )

            self.channel_redis.delete(
                self.continuity_epoch_key
            )

            closed = await socket.receive_output(
                timeout=2
            )

            self.assertEqual(
                closed,
                {
                    "type": "websocket.close",
                    "code": (
                        WS_CLOSE_SERVICE_UNAVAILABLE
                    ),
                },
            )

            # Un socket ya abierto nunca recrea el epoch.
            self.assertIsNone(
                self.channel_redis.get(
                    self.continuity_epoch_key
                )
            )

            await self._disconnect(
                socket
            )

    async def test_ws_024_changed_continuity_epoch_closes_1013(
        self,
    ):
        with patch.object(
            messaging_consumers,
            "WS_CONNECTION_HEALTH_INTERVAL_SECONDS",
            0.05,
        ):
            socket = self._communicator(
                ticket=self._issue_ticket().ticket
            )

            accepted = await self._connect(
                socket
            )

            self.assertEqual(
                accepted["type"],
                "websocket.accept",
            )

            await socket.receive_output(
                timeout=3
            )

            self.channel_redis.set(
                self.continuity_epoch_key,
                "different-realtime-generation",
            )

            closed = await socket.receive_output(
                timeout=2
            )

            self.assertEqual(
                closed,
                {
                    "type": "websocket.close",
                    "code": (
                        WS_CLOSE_SERVICE_UNAVAILABLE
                    ),
                },
            )

            await self._disconnect(
                socket
            )

    async def test_ws_025_continuity_redis_failure_during_connect_releases_lease(
        self,
    ):
        unavailable = Redis.from_url(
            "redis://127.0.0.1:1/0",
            socket_connect_timeout=0.2,
            socket_timeout=0.2,
            decode_responses=True,
        )

        issued = self._issue_ticket()

        try:
            with patch.object(
                ws_continuity,
                "_redis_client",
                return_value=unavailable,
            ):
                socket = self._communicator(
                    ticket=issued.ticket
                )

                closed = await self._connect(
                    socket
                )

                self.assertEqual(
                    closed,
                    {
                        "type": "websocket.close",
                        "code": (
                            WS_CLOSE_SERVICE_UNAVAILABLE
                        ),
                    },
                )

                await socket.wait(
                    timeout=3
                )

            lease_keys = list(
                self.redis.scan_iter(
                    match=f"{self.lease_prefix}:*"
                )
            )

            self.assertEqual(
                lease_keys,
                [],
            )

            # El fallo ocurre después de GETDEL:
            # el ticket sigue siendo one-shot y ya fue consumido.
            retry = self._communicator(
                ticket=issued.ticket
            )

            closed = await self._connect(
                retry
            )

            self.assertEqual(
                closed,
                {
                    "type": "websocket.close",
                    "code": WS_CLOSE_AUTH_INVALID,
                },
            )

            await retry.wait(
                timeout=3
            )
        finally:
            unavailable.close()

    async def test_ws_026_continuity_change_during_handshake_fails_before_accept(
        self,
    ):
        continuity_mock = AsyncMock(
            return_value=False
        )

        with patch.object(
            messaging_consumers,
            "_check_realtime_continuity",
            continuity_mock,
        ):
            socket = self._communicator(
                ticket=self._issue_ticket().ticket
            )

            closed = await self._connect(
                socket
            )

            self.assertEqual(
                closed,
                {
                    "type": "websocket.close",
                    "code": (
                        WS_CLOSE_SERVICE_UNAVAILABLE
                    ),
                },
            )

            await socket.wait(
                timeout=3
            )

        lease_keys = list(
            self.redis.scan_iter(
                match=f"{self.lease_prefix}:*"
            )
        )

        self.assertEqual(
            lease_keys,
            [],
        )

    async def test_ws_027_health_loop_refreshes_group_membership(
        self,
    ):
        group_add_mock = AsyncMock(
            return_value=None
        )

        with (
            patch.object(
                messaging_consumers,
                "WS_CONNECTION_HEALTH_INTERVAL_SECONDS",
                0.05,
            ),
            patch(
                "channels_redis.core."
                "RedisChannelLayer.group_add",
                new=group_add_mock,
            ),
        ):
            socket = self._communicator(
                ticket=self._issue_ticket().ticket
            )

            accepted = await self._connect(
                socket
            )

            self.assertEqual(
                accepted["type"],
                "websocket.accept",
            )

            await socket.receive_output(
                timeout=3
            )

            await messaging_consumers.asyncio.sleep(
                0.18
            )

            # 1 llamada del connect + >=1 refresh del health loop.
            self.assertGreaterEqual(
                group_add_mock.await_count,
                2,
            )

            await self._disconnect(
                socket
            )

    async def test_ws_028_group_refresh_failure_closes_1013(
        self,
    ):
        group_add_mock = AsyncMock(
            side_effect=(
                None,
                RuntimeError(
                    "simulated channel redis failure"
                ),
            )
        )

        with (
            patch.object(
                messaging_consumers,
                "WS_CONNECTION_HEALTH_INTERVAL_SECONDS",
                0.05,
            ),
            patch(
                "channels_redis.core."
                "RedisChannelLayer.group_add",
                new=group_add_mock,
            ),
        ):
            socket = self._communicator(
                ticket=self._issue_ticket().ticket
            )

            accepted = await self._connect(
                socket
            )

            self.assertEqual(
                accepted["type"],
                "websocket.accept",
            )

            await socket.receive_output(
                timeout=3
            )

            closed = await socket.receive_output(
                timeout=2
            )

            self.assertEqual(
                closed,
                {
                    "type": "websocket.close",
                    "code": (
                        WS_CLOSE_SERVICE_UNAVAILABLE
                    ),
                },
            )

            self.assertGreaterEqual(
                group_add_mock.await_count,
                2,
            )

            await self._disconnect(
                socket
            )
