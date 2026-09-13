"""
Consumer WebSocket user-scoped de Messaging.

El socket:
- se autentica mediante ticket one-shot;
- nunca recibe Access/Refresh JWT;
- entra únicamente en su grupo interno de User;
- no acepta comandos de negocio del cliente.
"""

import asyncio
import time

from django.conf import settings

from channels.db import database_sync_to_async
from channels.generic.websocket import (
    AsyncJsonWebsocketConsumer,
)

from modules.messaging.api.serializers import (
    MessageOutputSerializer,
)
from modules.messaging.crypto import (
    MessagingCryptoError,
)
from modules.messaging.exceptions import (
    ConversationScopeError,
    MessagingDomainError,
)
from modules.messaging.read_services import (
    get_realtime_message_for_child,
)
from modules.messaging.ws_auth import (
    WSTicketUnavailableError,
    consume_ws_ticket,
)


WS_SUBPROTOCOL = "heykids.v1"
WS_TICKET_PROTOCOL_PREFIX = "heykids.ticket."

WS_CLOSE_PROTOCOL_VIOLATION = 4400
WS_CLOSE_AUTH_INVALID = 4401
WS_CLOSE_NOT_ALLOWED = 4403
WS_CLOSE_RATE_LIMITED = 4429
WS_CLOSE_SERVER_ERROR = 1011
WS_CLOSE_SERVICE_UNAVAILABLE = 1013


def messaging_user_group_name(user_id):
    """
    Grupo interno determinista.

    No se expone como contrato cliente ni se permite que el
    cliente elija grupos arbitrariamente.
    """

    return f"messaging.user.{user_id}"


def _get_origin(scope):
    origins = [
        value.decode(
            "latin1"
        )
        for name, value in scope.get(
            "headers",
            [],
        )
        if name.lower() == b"origin"
    ]

    if not origins:
        return None

    if len(origins) != 1:
        return False

    return origins[0]


def _origin_is_allowed(scope):
    """
    Browser:
        Origin presente -> allowlist estricta.

    Native:
        Origin ausente -> no rechazar sólo por ausencia.
    """

    origin = _get_origin(scope)

    if origin is None:
        return True

    if origin is False:
        return False

    return origin in set(
        settings.MESSAGING_WS_ALLOWED_ORIGINS
    )


def _extract_ticket(scope):
    """
    Transporte físico del ticket mediante WebSocket subprotocols.

    Esperamos exactamente:
        heykids.v1
        heykids.ticket.<opaque-ticket>
    """

    protocols = list(
        scope.get(
            "subprotocols",
            [],
        )
    )

    if len(protocols) != 2:
        return None

    if protocols.count(
        WS_SUBPROTOCOL
    ) != 1:
        return None

    ticket_protocols = [
        protocol
        for protocol in protocols
        if protocol.startswith(
            WS_TICKET_PROTOCOL_PREFIX
        )
    ]

    if len(ticket_protocols) != 1:
        return None

    raw_ticket = ticket_protocols[
        0
    ][len(WS_TICKET_PROTOCOL_PREFIX):]

    if not raw_ticket:
        return None

    return raw_ticket


@database_sync_to_async
def _consume_ticket(raw_ticket):
    return consume_ws_ticket(
        raw_ticket=raw_ticket
    )


@database_sync_to_async
def _get_realtime_message(
    *,
    child,
    conversation_id,
    message_id,
):
    return get_realtime_message_for_child(
        child=child,
        conversation_id=conversation_id,
        message_id=message_id,
    )


class MessagingConsumer(
    AsyncJsonWebsocketConsumer
):
    async def connect(self):
        self.messaging_user = None
        self.messaging_group = None
        self._group_joined = False
        self._access_deadline_task = None

        # El Origin se valida antes de GETDEL para que un browser
        # no confiable no pueda quemar un ticket válido.
        if not _origin_is_allowed(
            self.scope
        ):
            await self.close(
                code=WS_CLOSE_NOT_ALLOWED
            )
            return

        raw_ticket = _extract_ticket(
            self.scope
        )

        if raw_ticket is None:
            await self.close(
                code=WS_CLOSE_AUTH_INVALID
            )
            return

        try:
            authentication = (
                await _consume_ticket(
                    raw_ticket
                )
            )
        except WSTicketUnavailableError:
            await self.close(
                code=(
                    WS_CLOSE_SERVICE_UNAVAILABLE
                )
            )
            return

        if authentication is None:
            await self.close(
                code=WS_CLOSE_AUTH_INVALID
            )
            return

        self.messaging_user = (
            authentication.user
        )
        self.scope["user"] = (
            self.messaging_user
        )
        self.access_expires_at = (
            authentication.access_expires_at
        )

        self.messaging_group = (
            messaging_user_group_name(
                self.messaging_user.pk
            )
        )

        try:
            await self.channel_layer.group_add(
                self.messaging_group,
                self.channel_name,
            )
        except Exception:
            await self.close(
                code=(
                    WS_CLOSE_SERVICE_UNAVAILABLE
                )
            )
            return

        self._group_joined = True

        await self.accept(
            subprotocol=WS_SUBPROTOCOL
        )

        self._access_deadline_task = (
            asyncio.create_task(
                self._close_at_access_deadline()
            )
        )

        await self.send_json({
            "type": "connection.ready",
            "version": 1,
            "data": {},
        })

    async def internal_message_created(
        self,
        event,
    ):
        """
        Convierte el evento técnico mínimo del Channel Layer
        en el contrato público message.created.

        Nunca confía en que el evento técnico por sí mismo
        autorice el delivery.
        """

        if (
            not isinstance(event, dict)
            or set(event) != {
                "type",
                "message_id",
                "conversation_id",
            }
            or event.get("type")
            != "internal.message_created"
        ):
            return

        try:
            item = await _get_realtime_message(
                child=self.messaging_user,
                conversation_id=(
                    event["conversation_id"]
                ),
                message_id=event["message_id"],
            )

        except ConversationScopeError:
            # El User dejó de ser un CHILD elegible mientras
            # el socket continuaba abierto.
            await self.close(
                code=WS_CLOSE_NOT_ALLOWED
            )
            return

        except (
            MessagingDomainError,
            MessagingCryptoError,
        ):
            # Recurso inconsistente, crypto inválida o fallo
            # recuperable por posterior catch-up.
            # No enviamos payload parcial ni body=null.
            return

        except Exception:
            await self.close(
                code=WS_CLOSE_SERVER_ERROR
            )
            return

        if item is None:
            # Message inexistente, conversation mismatch,
            # socket ajeno o comunicación actualmente
            # bloqueada/revocada.
            return

        try:
            serialized_message = (
                MessageOutputSerializer(
                    item
                ).data
            )
        except Exception:
            await self.close(
                code=WS_CLOSE_SERVER_ERROR
            )
            return

        # authorization_transaction() terminó antes de llegar
        # aquí. Nunca sostenemos el advisory gate durante I/O.
        await self.send_json({
            "type": "message.created",
            "version": 1,
            "data": {
                "message": (
                    serialized_message
                ),
            },
        })


    async def disconnect(
        self,
        close_code,
    ):
        deadline_task = getattr(
            self,
            "_access_deadline_task",
            None,
        )

        if deadline_task is not None:
            deadline_task.cancel()

        if (
            getattr(
                self,
                "_group_joined",
                False,
            )
            and getattr(
                self,
                "messaging_group",
                None,
            )
        ):
            try:
                await (
                    self.channel_layer
                    .group_discard(
                        self.messaging_group,
                        self.channel_name,
                    )
                )
            except Exception:
                # Disconnect es best-effort.
                pass

        self._group_joined = False

    async def receive(
        self,
        text_data=None,
        bytes_data=None,
        **kwargs,
    ):
        """
        M4 no posee commands de negocio WebSocket.

        Cualquier frame de aplicación enviado por el cliente
        constituye protocol violation.
        """

        await self.close(
            code=WS_CLOSE_PROTOCOL_VIOLATION
        )

    async def _close_at_access_deadline(
        self,
    ):
        delay = max(
            0.0,
            self.access_expires_at
            - time.time(),
        )

        try:
            await asyncio.sleep(delay)

            await self.close(
                code=WS_CLOSE_AUTH_INVALID
            )
        except asyncio.CancelledError:
            return
