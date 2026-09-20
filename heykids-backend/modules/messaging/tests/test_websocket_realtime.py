import json
import time
import uuid
from unittest.mock import patch

from asgiref.testing import (
    ApplicationCommunicator,
)
from channels.db import database_sync_to_async
from channels.layers import get_channel_layer

from django.conf import settings
from django.test import TransactionTestCase

from redis import Redis

from config.asgi import application

from modules.accounts.models import User
from modules.contacts.models import (
    ContactApproval,
    ContactApprovalDecision,
    ContactRelationship,
)
from modules.contacts.services import (
    block_contact,
    create_contact_request_by_alias,
    decide_contact_request,
)
from modules.families.models import (
    Family,
    FamilyMembership,
    GuardianRelationship,
    GuardianRole,
)
from modules.messaging import ws_auth
from modules.messaging.consumers import (
    WS_CLOSE_NOT_ALLOWED,
    WS_SUBPROTOCOL,
    WS_TICKET_PROTOCOL_PREFIX,
    messaging_user_group_name,
)
from modules.messaging.services import (
    resolve_conversation,
    send_message,
)
from modules.messaging.ws_auth import (
    issue_ws_ticket,
)


@database_sync_to_async
def _block_relationship(
    *,
    blocker_id,
    relationship_id,
):
    blocker = User.objects.get(
        pk=blocker_id
    )

    block_contact(
        blocker=blocker,
        relationship_id=relationship_id,
    )


@database_sync_to_async
def _deactivate_user(
    *,
    user_id,
):
    User.objects.filter(
        pk=user_id
    ).update(
        is_active=False
    )


class MessagingWebSocketRealtimeTests(
    TransactionTestCase
):
    def setUp(self):
        self.primary_a = (
            User.objects.create_adult(
                email=(
                    "m4.ws.rt.primary.a@example.com"
                ),
                alias="m4.ws.rt.primary.a",
                password="SecurePassword123!",
            )
        )
        self.primary_b = (
            User.objects.create_adult(
                email=(
                    "m4.ws.rt.primary.b@example.com"
                ),
                alias="m4.ws.rt.primary.b",
                password="SecurePassword123!",
            )
        )

        self.child_a = User.objects.create_child(
            alias="m4.ws.rt.child.a"
        )
        self.child_b = User.objects.create_child(
            alias="m4.ws.rt.child.b"
        )
        self.outsider = User.objects.create_child(
            alias="m4.ws.rt.outsider"
        )

        self.family_a = Family.objects.create(
            name="M4 WS RT Family A",
            created_by=self.primary_a,
        )
        self.family_b = Family.objects.create(
            name="M4 WS RT Family B",
            created_by=self.primary_b,
        )

                # M4.5 — Doble tutela de los menores participantes.
        # El usuario outsider conserva su configuración original.

        self.secondary_a = User.objects.create_adult(
            email="m4.ws.rt.secondary.a@example.com",
            alias="m4.ws.rt.secondary.a",
            password="SecurePassword123!",
        )

        self.secondary_b = User.objects.create_adult(
            email="m4.ws.rt.secondary.b@example.com",
            alias="m4.ws.rt.secondary.b",
            password="SecurePassword123!",
        )

        for family, primary, secondary, child in (
            (
                self.family_a,
                self.primary_a,
                self.secondary_a,
                self.child_a,
            ),
            (
                self.family_b,
                self.primary_b,
                self.secondary_b,
                self.child_b,
            ),
        ):
            FamilyMembership.objects.create(
                family=family,
                user=primary,
            )

            FamilyMembership.objects.create(
                family=family,
                user=secondary,
            )

            FamilyMembership.objects.create(
                family=family,
                user=child,
            )

            GuardianRelationship.objects.create(
                family=family,
                guardian=primary,
                child=child,
                role=GuardianRole.PRIMARY,
                created_by=primary,
            )

            GuardianRelationship.objects.create(
                family=family,
                guardian=secondary,
                child=child,
                role=GuardianRole.SECONDARY,
                created_by=primary,
            )


        request = (
            create_contact_request_by_alias(
                requester=self.child_a,
                alias=self.child_b.alias,
            )
        )

        approval_a = ContactApproval.objects.get(
            contact_request=request,
            child=self.child_a,
        )
        approval_b = ContactApproval.objects.get(
            contact_request=request,
            child=self.child_b,
        )

        decide_contact_request(
            guardian=self.primary_a,
            approval_id=approval_a.pk,
            decision=(
                ContactApprovalDecision.APPROVED
            ),
        )
        decide_contact_request(
            guardian=self.primary_b,
            approval_id=approval_b.pk,
            decision=(
                ContactApprovalDecision.APPROVED
            ),
        )

        self.relationship = (
            ContactRelationship.objects.get(
                source_request=request
            )
        )

        resolved = resolve_conversation(
            child=self.child_a,
            relationship_id=(
                self.relationship.pk
            ),
        )
        self.conversation = (
            resolved.conversation
        )

        sent = send_message(
            sender=self.child_a,
            conversation_id=(
                self.conversation.pk
            ),
            client_message_id=uuid.uuid4(),
            body="Hola realtime",
        )
        self.message = sent.message

        self.ticket_prefix = (
            "heykids:messaging:ws-ticket:"
            f"rt-test:{uuid.uuid4().hex}"
        )

        prefix_patcher = patch.object(
            ws_auth,
            "WS_TICKET_KEY_PREFIX",
            self.ticket_prefix,
        )
        prefix_patcher.start()
        self.addCleanup(
            prefix_patcher.stop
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
                match=f"{self.ticket_prefix}:*"
            )
        )

        if keys:
            self.redis.delete(*keys)

    def _issue_ticket(
        self,
        user,
    ):
        return issue_ws_ticket(
            user_id=user.pk,
            access_expires_at=(
                int(time.time()) + 120
            ),
        )

    def _communicator(
        self,
        *,
        ticket,
    ):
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
                "raw_path": (
                    b"/ws/v1/messaging/"
                ),
                "query_string": b"",
                "root_path": "",
                "headers": [],
                "subprotocols": [
                    WS_SUBPROTOCOL,
                    (
                        WS_TICKET_PROTOCOL_PREFIX
                        + ticket
                    ),
                ],
                "client": (
                    "127.0.0.1",
                    50000,
                ),
                "server": (
                    "testserver",
                    80,
                ),
            },
        )

    async def _open_socket(
        self,
        user,
    ):
        issued = self._issue_ticket(
            user
        )

        communicator = self._communicator(
            ticket=issued.ticket
        )

        await communicator.send_input({
            "type": "websocket.connect",
        })

        accepted = await (
            communicator.receive_output(
                timeout=3
            )
        )

        self.assertEqual(
            accepted["type"],
            "websocket.accept",
        )

        ready = await (
            communicator.receive_output(
                timeout=3
            )
        )

        self.assertEqual(
            json.loads(ready["text"]),
            {
                "type": "connection.ready",
                "version": 1,
                "data": {},
            },
        )

        return communicator

    async def _disconnect(
        self,
        communicator,
        *,
        code=1000,
    ):
        await communicator.send_input({
            "type": "websocket.disconnect",
            "code": code,
        })

        await communicator.wait(
            timeout=3
        )

    async def _send_internal(
        self,
        *,
        user,
        conversation_id=None,
        message_id=None,
    ):
        layer = get_channel_layer()

        await layer.group_send(
            messaging_user_group_name(
                user.pk
            ),
            {
                "type": (
                    "internal.message_created"
                ),
                "message_id": str(
                    message_id
                    or self.message.pk
                ),
                "conversation_id": str(
                    conversation_id
                    or self.conversation.pk
                ),
            },
        )

    async def _receive_public_message(
        self,
        communicator,
    ):
        output = await (
            communicator.receive_output(
                timeout=3
            )
        )

        self.assertEqual(
            output["type"],
            "websocket.send",
        )

        return json.loads(
            output["text"]
        )

    async def test_ws_rt_001_sender_receives_message_created(
        self,
    ):
        socket = await self._open_socket(
            self.child_a
        )

        await self._send_internal(
            user=self.child_a
        )

        event = await (
            self._receive_public_message(
                socket
            )
        )

        self.assertEqual(
            event["type"],
            "message.created",
        )
        self.assertEqual(
            event["version"],
            1,
        )

        message = event["data"]["message"]

        self.assertEqual(
            set(message),
            {
                "id",
                "conversation_id",
                "sequence",
                "body",
                "sent_by_me",
                "client_message_id",
                "created_at",
                "cursor",
            },
        )
        self.assertEqual(
            message["id"],
            str(self.message.pk),
        )
        self.assertEqual(
            message["conversation_id"],
            str(self.conversation.pk),
        )
        self.assertEqual(
            message["body"],
            "Hola realtime",
        )
        self.assertTrue(
            message["sent_by_me"]
        )
        self.assertEqual(
            message["client_message_id"],
            str(
                self.message.client_message_id
            ),
        )
        self.assertTrue(
            message["cursor"]
        )

        await self._disconnect(socket)

    async def test_ws_rt_002_recipient_hides_client_message_id(
        self,
    ):
        socket = await self._open_socket(
            self.child_b
        )

        await self._send_internal(
            user=self.child_b
        )

        event = await (
            self._receive_public_message(
                socket
            )
        )

        message = event["data"]["message"]

        self.assertFalse(
            message["sent_by_me"]
        )
        self.assertIsNone(
            message["client_message_id"]
        )
        self.assertEqual(
            message["body"],
            "Hola realtime",
        )

        await self._disconnect(socket)

    async def test_ws_rt_003_foreign_socket_drops_event(
        self,
    ):
        socket = await self._open_socket(
            self.outsider
        )

        await self._send_internal(
            user=self.outsider
        )

        self.assertTrue(
            await socket.receive_nothing(
                timeout=0.3
            )
        )

        await self._disconnect(socket)

    async def test_ws_rt_004_blocked_relationship_drops_event(
        self,
    ):
        socket = await self._open_socket(
            self.child_b
        )

        await _block_relationship(
            blocker_id=self.child_a.pk,
            relationship_id=(
                self.relationship.pk
            ),
        )

        await self._send_internal(
            user=self.child_b
        )

        self.assertTrue(
            await socket.receive_nothing(
                timeout=0.3
            )
        )

        await self._disconnect(socket)

    async def test_ws_rt_005_inactive_user_closes_socket(
        self,
    ):
        socket = await self._open_socket(
            self.child_b
        )

        await _deactivate_user(
            user_id=self.child_b.pk
        )

        await self._send_internal(
            user=self.child_b
        )

        closed = await (
            socket.receive_output(
                timeout=3
            )
        )

        self.assertEqual(
            closed,
            {
                "type": "websocket.close",
                "code": WS_CLOSE_NOT_ALLOWED,
            },
        )

        await self._disconnect(
            socket,
            code=WS_CLOSE_NOT_ALLOWED,
        )

    async def test_ws_rt_006_conversation_mismatch_is_dropped(
        self,
    ):
        socket = await self._open_socket(
            self.child_b
        )

        await self._send_internal(
            user=self.child_b,
            conversation_id=uuid.uuid4(),
        )

        self.assertTrue(
            await socket.receive_nothing(
                timeout=0.3
            )
        )

        await self._disconnect(socket)

    async def test_ws_rt_007_missing_message_is_dropped(
        self,
    ):
        socket = await self._open_socket(
            self.child_b
        )

        await self._send_internal(
            user=self.child_b,
            message_id=uuid.uuid4(),
        )

        self.assertTrue(
            await socket.receive_nothing(
                timeout=0.3
            )
        )

        await self._disconnect(socket)

    async def test_ws_rt_008_multi_device_group_fanout(
        self,
    ):
        socket_a = await self._open_socket(
            self.child_b
        )
        socket_b = await self._open_socket(
            self.child_b
        )

        await self._send_internal(
            user=self.child_b
        )

        event_a = await (
            self._receive_public_message(
                socket_a
            )
        )
        event_b = await (
            self._receive_public_message(
                socket_b
            )
        )

        self.assertEqual(
            event_a["data"]["message"]["id"],
            str(self.message.pk),
        )
        self.assertEqual(
            event_b["data"]["message"]["id"],
            str(self.message.pk),
        )

        await self._disconnect(socket_a)
        await self._disconnect(socket_b)

    @database_sync_to_async
    def _tamper_ciphertext(
        self,
        *,
        message_id,
    ):
        from modules.messaging.models import (
            Message,
        )

        updated = (
            Message.objects
            .filter(pk=message_id)
            .update(
                ciphertext=b"\x00" * 32
            )
        )

        if updated != 1:
            raise RuntimeError(
                "No se pudo corromper Message."
            )

    @database_sync_to_async
    def _create_additional_message(
        self,
        *,
        body,
    ):
        sender = User.objects.get(
            pk=self.child_a.pk
        )

        result = send_message(
            sender=sender,
            conversation_id=(
                self.conversation.pk
            ),
            client_message_id=uuid.uuid4(),
            body=body,
        )

        return result.message.pk

    async def test_ws_rt_009_technical_event_with_extra_payload_is_dropped(
        self,
    ):
        socket = await self._open_socket(
            self.child_b
        )

        layer = get_channel_layer()

        # Simulamos un publisher defectuoso que intenta
        # contaminar el evento técnico con plaintext.
        await layer.group_send(
            messaging_user_group_name(
                self.child_b.pk
            ),
            {
                "type": (
                    "internal.message_created"
                ),
                "message_id": str(
                    self.message.pk
                ),
                "conversation_id": str(
                    self.conversation.pk
                ),
                "body": "NO DEBE VIAJAR",
            },
        )

        self.assertTrue(
            await socket.receive_nothing(
                timeout=0.3
            )
        )

        # El socket no se destruye por un evento técnico
        # inválido. Un evento posterior correcto funciona.
        await self._send_internal(
            user=self.child_b
        )

        event = await (
            self._receive_public_message(
                socket
            )
        )

        self.assertEqual(
            event["data"]["message"]["id"],
            str(self.message.pk),
        )

        await self._disconnect(
            socket
        )

    async def test_ws_rt_010_crypto_failure_drops_event_and_socket_survives(
        self,
    ):
        # Creamos primero el Message válido. Desde M4.12.12
        # send_message() hace dispatch automático post-commit;
        # al no existir todavía este socket, ese dispatch no
        # puede contaminar las assertions posteriores.
        valid_message_id = (
            await self._create_additional_message(
                body="Mensaje posterior válido",
            )
        )

        socket = await self._open_socket(
            self.child_b
        )

        await self._tamper_ciphertext(
            message_id=self.message.pk
        )

        await self._send_internal(
            user=self.child_b,
            message_id=self.message.pk,
        )

        # Un Message criptográficamente inválido jamás
        # produce body=null ni payload parcial.
        self.assertTrue(
            await socket.receive_nothing(
                timeout=0.3
            )
        )

        # La conexión continúa utilizable: enviamos manualmente
        # un evento técnico para otro Message válido ya durable.
        await self._send_internal(
            user=self.child_b,
            message_id=valid_message_id,
        )

        event = await (
            self._receive_public_message(
                socket
            )
        )

        message = event[
            "data"
        ]["message"]

        self.assertEqual(
            message["id"],
            str(valid_message_id),
        )
        self.assertEqual(
            message["body"],
            "Mensaje posterior válido",
        )

        await self._disconnect(
            socket
        )

    @database_sync_to_async
    def _send_with_client_id(
        self,
        *,
        client_message_id,
        body,
    ):
        sender = User.objects.get(
            pk=self.child_a.pk
        )

        result = send_message(
            sender=sender,
            conversation_id=(
                self.conversation.pk
            ),
            client_message_id=(
                client_message_id
            ),
            body=body,
        )

        return (
            result.message.pk,
            result.created,
        )

    async def test_ws_rt_011_service_dispatches_sender_and_recipient(
        self,
    ):
        """
        Camino E2E real:

        send_message
        -> PostgreSQL COMMIT
        -> on_commit
        -> Redis Channel Layer
        -> sender/recipient groups
        -> Consumers
        -> message.created
        """

        sender_socket = (
            await self._open_socket(
                self.child_a
            )
        )
        recipient_socket = (
            await self._open_socket(
                self.child_b
            )
        )

        message_id, created = (
            await self._send_with_client_id(
                client_message_id=(
                    uuid.uuid4()
                ),
                body="Dispatch automático",
            )
        )

        self.assertTrue(created)

        sender_event = (
            await self._receive_public_message(
                sender_socket
            )
        )
        recipient_event = (
            await self._receive_public_message(
                recipient_socket
            )
        )

        sender_message = sender_event[
            "data"
        ]["message"]

        recipient_message = recipient_event[
            "data"
        ]["message"]

        self.assertEqual(
            sender_message["id"],
            str(message_id),
        )
        self.assertEqual(
            recipient_message["id"],
            str(message_id),
        )

        self.assertTrue(
            sender_message["sent_by_me"]
        )
        self.assertFalse(
            recipient_message["sent_by_me"]
        )

        self.assertIsNotNone(
            sender_message[
                "client_message_id"
            ]
        )
        self.assertIsNone(
            recipient_message[
                "client_message_id"
            ]
        )

        self.assertEqual(
            sender_message["body"],
            "Dispatch automático",
        )
        self.assertEqual(
            recipient_message["body"],
            "Dispatch automático",
        )

        await self._disconnect(
            sender_socket
        )
        await self._disconnect(
            recipient_socket
        )

    async def test_ws_rt_012_idempotent_replay_does_not_redispatch(
        self,
    ):
        socket = await self._open_socket(
            self.child_b
        )

        client_id = uuid.uuid4()

        first_id, first_created = (
            await self._send_with_client_id(
                client_message_id=client_id,
                body="Una sola entrega",
            )
        )

        self.assertTrue(
            first_created
        )

        first_event = (
            await self._receive_public_message(
                socket
            )
        )

        self.assertEqual(
            first_event[
                "data"
            ]["message"]["id"],
            str(first_id),
        )

        second_id, second_created = (
            await self._send_with_client_id(
                client_message_id=client_id,
                body="Una sola entrega",
            )
        )

        self.assertFalse(
            second_created
        )
        self.assertEqual(
            first_id,
            second_id,
        )

        # El replay REST devuelve el Message histórico,
        # pero no crea un segundo evento realtime.
        self.assertTrue(
            await socket.receive_nothing(
                timeout=0.4
            )
        )

        await self._disconnect(
            socket
        )

    def test_ws_rt_013_dispatch_callback_runs_after_commit(
        self,
    ):
        """
        Prueba directamente la frontera transaccional.

        Cuando el callback se ejecuta:
        - ya no estamos dentro de atomic();
        - el Message ya existe en PostgreSQL.
        """

        from django.db import connection

        from modules.messaging.models import (
            Message,
        )

        observations = {}

        def probe_dispatch(**kwargs):
            observations[
                "in_atomic_block"
            ] = connection.in_atomic_block

            observations[
                "message_exists"
            ] = (
                Message.objects
                .filter(
                    pk=kwargs["message_id"]
                )
                .exists()
            )

        sender = User.objects.get(
            pk=self.child_a.pk
        )

        with patch(
            "modules.messaging.services."
            "dispatch_message_created",
            side_effect=probe_dispatch,
        ) as dispatcher:
            result = send_message(
                sender=sender,
                conversation_id=(
                    self.conversation.pk
                ),
                client_message_id=(
                    uuid.uuid4()
                ),
                body="Commit antes de realtime",
            )

        self.assertTrue(
            result.created
        )

        dispatcher.assert_called_once()

        self.assertFalse(
            observations[
                "in_atomic_block"
            ]
        )
        self.assertTrue(
            observations[
                "message_exists"
            ]
        )

    def test_ws_rt_014_channel_layer_failure_does_not_rollback_message(
        self,
    ):
        """
        El estado realtime es best-effort.

        La ausencia del Channel Layer posterior al COMMIT no
        invalida ni elimina el Message durable.
        """

        from modules.messaging.models import (
            Message,
        )

        sender = User.objects.get(
            pk=self.child_a.pk
        )

        with patch(
            "modules.messaging.realtime."
            "get_channel_layer",
            return_value=None,
        ):
            result = send_message(
                sender=sender,
                conversation_id=(
                    self.conversation.pk
                ),
                client_message_id=(
                    uuid.uuid4()
                ),
                body=(
                    "Persiste aunque realtime falle"
                ),
            )

        self.assertTrue(
            result.created
        )

        self.assertTrue(
            Message.objects.filter(
                pk=result.message.pk
            ).exists()
        )

        stored = Message.objects.get(
            pk=result.message.pk
        )

        self.assertEqual(
            stored.sequence,
            result.message.sequence,
        )

    @database_sync_to_async
    def _message_cursor(
        self,
        *,
        message_id,
    ):
        from modules.messaging.models import (
            Message,
        )
        from modules.messaging.pagination import (
            encode_message_cursor,
        )

        message = Message.objects.get(
            pk=message_id
        )

        return encode_message_cursor(
            conversation_id=(
                message.conversation_id
            ),
            sequence=message.sequence,
            message_id=message.pk,
        )

    @database_sync_to_async
    def _catchup_after(
        self,
        *,
        child_id,
        cursor,
        limit=50,
    ):
        from modules.messaging.read_services import (
            get_message_page_for_child,
        )

        child = User.objects.get(
            pk=child_id
        )

        page = get_message_page_for_child(
            child=child,
            conversation_id=(
                self.conversation.pk
            ),
            after=cursor,
            limit=limit,
        )

        return {
            "ids": [
                str(item.message.id)
                for item in page.results
            ],
            "sequences": [
                item.message.sequence
                for item in page.results
            ],
            "bodies": [
                item.message.body
                for item in page.results
            ],
            "cursors": [
                item.cursor
                for item in page.results
            ],
            "next_cursor": page.next_cursor,
            "has_more": page.has_more,
        }

    @database_sync_to_async
    def _create_message_without_realtime(
        self,
        *,
        body,
    ):
        """
        Simula un Message committed cuyo dispatch realtime
        se perdió después del COMMIT.
        """

        sender = User.objects.get(
            pk=self.child_a.pk
        )

        with patch(
            "modules.messaging.services."
            "dispatch_message_created",
            return_value=False,
        ):
            result = send_message(
                sender=sender,
                conversation_id=(
                    self.conversation.pk
                ),
                client_message_id=(
                    uuid.uuid4()
                ),
                body=body,
            )

        return result.message.pk

    async def test_ws_rt_015_lost_dispatch_is_recovered_after_reconnect_catchup(
        self,
    ):
        """
        Gap final silencioso:

        cursor durable = M1
        M2 hace COMMIT
        realtime M2 se pierde
        reconnect WSS
        connection.ready
        REST after M1 recupera M2
        """

        cursor = await self._message_cursor(
            message_id=self.message.pk
        )

        missed_id = (
            await self._create_message_without_realtime(
                body="Realtime perdido",
            )
        )

        # El reconnect ocurre antes del catch-up.
        socket = await self._open_socket(
            self.child_b
        )

        page = await self._catchup_after(
            child_id=self.child_b.pk,
            cursor=cursor,
        )

        self.assertEqual(
            page["sequences"],
            [2],
        )
        self.assertEqual(
            page["ids"],
            [str(missed_id)],
        )
        self.assertEqual(
            page["bodies"],
            ["Realtime perdido"],
        )
        self.assertFalse(
            page["has_more"]
        )

        # El Message no apareció mágicamente por realtime:
        # fue recuperado por la fuente durable.
        self.assertTrue(
            await socket.receive_nothing(
                timeout=0.3
            )
        )

        await self._disconnect(
            socket
        )

    async def test_ws_rt_016_gap_high_sequence_catchup_returns_missing_range_and_duplicate_identity(
        self,
    ):
        """
        El cliente confirmó M1 y recibe M4 por WSS.

        No puede mover su cursor durable directamente a 4:
        REST after M1 debe devolver M2, M3 y M4.
        M4 aparece con el mismo Message.id en ambos transportes.
        """

        cursor = await self._message_cursor(
            message_id=self.message.pk
        )

        message_2 = (
            await self._create_additional_message(
                body="Gap 2",
            )
        )
        message_3 = (
            await self._create_additional_message(
                body="Gap 3",
            )
        )
        message_4 = (
            await self._create_additional_message(
                body="Gap 4",
            )
        )

        socket = await self._open_socket(
            self.child_b
        )

        # Sólo M4 llega por realtime.
        await self._send_internal(
            user=self.child_b,
            message_id=message_4,
        )

        realtime = (
            await self._receive_public_message(
                socket
            )
        )

        realtime_message = realtime[
            "data"
        ]["message"]

        self.assertEqual(
            realtime_message["sequence"],
            4,
        )

        page = await self._catchup_after(
            child_id=self.child_b.pk,
            cursor=cursor,
        )

        self.assertEqual(
            page["sequences"],
            [2, 3, 4],
        )
        self.assertEqual(
            page["ids"],
            [
                str(message_2),
                str(message_3),
                str(message_4),
            ],
        )

        # REST y WSS representan el mismo recurso.
        # Ésta es la identidad que el cliente usa para dedup.
        self.assertEqual(
            realtime_message["id"],
            page["ids"][-1],
        )

        merged_ids = (
            page["ids"]
            + [realtime_message["id"]]
        )

        self.assertEqual(
            len(set(merged_ids)),
            3,
        )

        await self._disconnect(
            socket
        )

    async def test_ws_rt_017_catchup_after_paginates_forward_without_duplicates(
        self,
    ):
        """
        Catch-up grande con limit pequeño.

        next_cursor siempre continúa hacia Messages más nuevos.
        """

        cursor = await self._message_cursor(
            message_id=self.message.pk
        )

        for number in range(2, 7):
            await self._create_additional_message(
                body=f"Catch-up {number}",
            )

        page_1 = await self._catchup_after(
            child_id=self.child_b.pk,
            cursor=cursor,
            limit=2,
        )

        self.assertEqual(
            page_1["sequences"],
            [2, 3],
        )
        self.assertTrue(
            page_1["has_more"]
        )
        self.assertIsNotNone(
            page_1["next_cursor"]
        )

        page_2 = await self._catchup_after(
            child_id=self.child_b.pk,
            cursor=page_1["next_cursor"],
            limit=2,
        )

        self.assertEqual(
            page_2["sequences"],
            [4, 5],
        )
        self.assertTrue(
            page_2["has_more"]
        )
        self.assertIsNotNone(
            page_2["next_cursor"]
        )

        page_3 = await self._catchup_after(
            child_id=self.child_b.pk,
            cursor=page_2["next_cursor"],
            limit=2,
        )

        self.assertEqual(
            page_3["sequences"],
            [6],
        )
        self.assertFalse(
            page_3["has_more"]
        )
        self.assertIsNone(
            page_3["next_cursor"]
        )

        all_sequences = (
            page_1["sequences"]
            + page_2["sequences"]
            + page_3["sequences"]
        )

        all_ids = (
            page_1["ids"]
            + page_2["ids"]
            + page_3["ids"]
        )

        self.assertEqual(
            all_sequences,
            [2, 3, 4, 5, 6],
        )
        self.assertEqual(
            len(all_ids),
            len(set(all_ids)),
        )

    async def test_ws_rt_018_realtime_arrival_order_is_not_authoritative(
        self,
    ):
        """
        WSS puede observar orden de llegada distinto del orden lógico.

        REST catch-up continúa siendo la reconciliación canónica
        por Message.sequence ASC.
        """

        cursor = await self._message_cursor(
            message_id=self.message.pk
        )

        message_2 = (
            await self._create_additional_message(
                body="Orden 2",
            )
        )
        await self._create_additional_message(
            body="Orden 3",
        )
        message_4 = (
            await self._create_additional_message(
                body="Orden 4",
            )
        )

        socket = await self._open_socket(
            self.child_b
        )

        # Inyectamos deliberadamente eventos fuera del orden
        # lógico de Message.sequence.
        await self._send_internal(
            user=self.child_b,
            message_id=message_4,
        )
        await self._send_internal(
            user=self.child_b,
            message_id=message_2,
        )

        first = await self._receive_public_message(
            socket
        )
        second = await self._receive_public_message(
            socket
        )

        self.assertEqual(
            [
                first["data"]["message"]["sequence"],
                second["data"]["message"]["sequence"],
            ],
            [4, 2],
        )

        page = await self._catchup_after(
            child_id=self.child_b.pk,
            cursor=cursor,
        )

        self.assertEqual(
            page["sequences"],
            [2, 3, 4],
        )

        await self._disconnect(
            socket
        )

    async def test_ws_rt_019_block_drops_realtime_but_historical_catchup_remains_available(
        self,
    ):
        """
        Un Message committed antes del block sigue siendo histórico.

        El mismo Message:
        - no debe admitirse para realtime después del block;
        - sí debe seguir disponible por catch-up REST.
        """

        cursor = await self._message_cursor(
            message_id=self.message.pk
        )

        historical_id = (
            await self._create_additional_message(
                body="Committed antes del block",
            )
        )

        socket = await self._open_socket(
            self.child_b
        )

        await _block_relationship(
            blocker_id=self.child_a.pk,
            relationship_id=(
                self.relationship.pk
            ),
        )

        await self._send_internal(
            user=self.child_b,
            message_id=historical_id,
        )

        # Fresh authorization impide realtime.
        self.assertTrue(
            await socket.receive_nothing(
                timeout=0.3
            )
        )

        # Pero la fuente histórica durable permanece legible.
        page = await self._catchup_after(
            child_id=self.child_b.pk,
            cursor=cursor,
        )

        self.assertEqual(
            page["sequences"],
            [2],
        )
        self.assertEqual(
            page["ids"],
            [str(historical_id)],
        )
        self.assertEqual(
            page["bodies"],
            ["Committed antes del block"],
        )

        await self._disconnect(
            socket
        )
