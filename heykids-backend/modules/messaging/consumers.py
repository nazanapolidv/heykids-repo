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
from uuid import UUID

from asgiref.sync import sync_to_async

from django.conf import settings

from rest_framework.exceptions import Throttled

from channels.db import database_sync_to_async
from channels.generic.websocket import (
    AsyncJsonWebsocketConsumer,
)

from modules.alerts.realtime import INTERNAL_ALERTS_REFRESH
from modules.alerts.realtime_services import (
    can_receive_alert_refresh,
)

from modules.messaging.api.serializers import (
    MessageOutputSerializer,
)
from modules.messaging.api.throttling import (
    MessagingRateLimitUnavailable,
    consume_ws_handshake_quota,
)
from modules.messaging.crypto import (
    MessagingCryptoError,
)
from modules.messaging.exceptions import (
    ConversationScopeError,
    MessagingDomainError,
)
from modules.messaging.adult_realtime_services import (
    get_realtime_message_for_participant,
)
from modules.messaging.realtime import (
    INTERNAL_MESSAGE_CREATED,
    messaging_user_group_name,
)
from modules.messaging.ws_auth import (
    WSTicketUnavailableError,
    consume_ws_ticket,
)
from modules.messaging.ws_continuity import (
    WSContinuityUnavailableError,
    check_ws_continuity,
    establish_ws_continuity,
)
from modules.messaging.ws_leases import (
    WSLeaseUnavailableError,
    admit_ws_connection,
    release_ws_connection,
    renew_ws_connection,
)


WS_SUBPROTOCOL = "heykids.v1"
WS_TICKET_PROTOCOL_PREFIX = "heykids.ticket."

WS_CLOSE_MESSAGE_TOO_BIG = 1009
WS_CLOSE_PROTOCOL_VIOLATION = 4400
WS_CLOSE_AUTH_INVALID = 4401
WS_CLOSE_NOT_ALLOWED = 4403
WS_CLOSE_RATE_LIMITED = 4429
WS_CLOSE_SERVER_ERROR = 1011
WS_CLOSE_SERVICE_UNAVAILABLE = 1013

WS_CONNECTION_HEALTH_INTERVAL_SECONDS = 30.0
WS_MAX_INBOUND_FRAME_BYTES = 16 * 1024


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


def _get_network_origin(scope):
    """
    Obtiene la identidad de red del peer ASGI.

    No confundir con el header HTTP Origin:
    esta identidad se utiliza para anti-abuso por IP/red.
    La normalización estricta ocurre en ws_leases.
    """

    client = scope.get("client")

    if (
        not isinstance(client, (list, tuple))
        or len(client) < 1
        or not isinstance(client[0], str)
        or not client[0]
    ):
        return None

    return client[0]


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


@sync_to_async(thread_sensitive=False)
def _consume_handshake_quota(
    *,
    origin,
):
    return consume_ws_handshake_quota(
        origin=origin
    )


@database_sync_to_async
def _consume_ticket(raw_ticket):
    return consume_ws_ticket(
        raw_ticket=raw_ticket
    )


@database_sync_to_async
def _admit_connection_lease(
    *,
    user_id,
    origin,
):
    return admit_ws_connection(
        user_id=user_id,
        origin=origin,
    )


@sync_to_async(thread_sensitive=False)
def _renew_connection_lease(
    lease,
):
    return renew_ws_connection(
        lease=lease
    )


@sync_to_async(thread_sensitive=False)
def _establish_realtime_continuity():
    return establish_ws_continuity()


@sync_to_async(thread_sensitive=False)
def _check_realtime_continuity(
    snapshot,
):
    return check_ws_continuity(
        snapshot=snapshot
    )


@database_sync_to_async
def _release_connection_lease(
    lease,
):
    return release_ws_connection(
        lease=lease
    )


@database_sync_to_async
def _get_realtime_message(
    *,
    child,
    conversation_id,
    message_id,
):
    return get_realtime_message_for_participant(
        actor=child,
        conversation_id=conversation_id,
        message_id=message_id,
    )



@database_sync_to_async
def _authorize_alerts_refresh(*, delivery_id, recipient_id):
    return can_receive_alert_refresh(
        delivery_id=delivery_id,
        recipient_id=recipient_id,
    )


class MessagingConsumer(
    AsyncJsonWebsocketConsumer
):
    async def connect(self):
        self.messaging_user = None
        self.messaging_group = None
        self.messaging_lease = None
        self.realtime_continuity = None
        self._group_joined = False
        self._access_deadline_task = None
        self._connection_health_task = None

        # El Origin se valida antes de GETDEL para que un browser
        # no confiable no pueda quemar un ticket válido.
        if not _origin_is_allowed(
            self.scope
        ):
            await self.close(
                code=WS_CLOSE_NOT_ALLOWED
            )
            return

        network_origin = _get_network_origin(
            self.scope
        )

        if network_origin is None:
            await self.close(
                code=(
                    WS_CLOSE_SERVICE_UNAVAILABLE
                )
            )
            return

        try:
            await _consume_handshake_quota(
                origin=network_origin
            )
        except Throttled:
            await self.close(
                code=WS_CLOSE_RATE_LIMITED
            )
            return
        except MessagingRateLimitUnavailable:
            await self.close(
                code=(
                    WS_CLOSE_SERVICE_UNAVAILABLE
                )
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

        try:
            self.messaging_lease = (
                await _admit_connection_lease(
                    user_id=(
                        self.messaging_user.pk
                    ),
                    origin=network_origin,
                )
            )
        except WSLeaseUnavailableError:
            await self.close(
                code=(
                    WS_CLOSE_SERVICE_UNAVAILABLE
                )
            )
            return

        if self.messaging_lease is None:
            await self.close(
                code=WS_CLOSE_RATE_LIMITED
            )
            return

        try:
            self.realtime_continuity = (
                await _establish_realtime_continuity()
            )
        except WSContinuityUnavailableError:
            await self._release_lease_best_effort()

            await self.close(
                code=(
                    WS_CLOSE_SERVICE_UNAVAILABLE
                )
            )
            return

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
            await self._release_lease_best_effort()

            await self.close(
                code=(
                    WS_CLOSE_SERVICE_UNAVAILABLE
                )
            )
            return

        self._group_joined = True

        # Cerramos la pequeña ventana entre obtener el snapshot
        # y registrar el channel en Redis. Si DB0 cambió durante
        # ese intervalo, el socket no debe llegar a aceptarse.
        try:
            continuity_ok = (
                await _check_realtime_continuity(
                    self.realtime_continuity
                )
            )
        except WSContinuityUnavailableError:
            continuity_ok = False

        if not continuity_ok:
            await self._discard_group_best_effort()
            await self._release_lease_best_effort()

            await self.close(
                code=(
                    WS_CLOSE_SERVICE_UNAVAILABLE
                )
            )
            return

        await self.accept(
            subprotocol=WS_SUBPROTOCOL
        )

        self._access_deadline_task = (
            asyncio.create_task(
                self._close_at_access_deadline()
            )
        )

        self._connection_health_task = (
            asyncio.create_task(
                self._connection_health_loop()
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
            != INTERNAL_MESSAGE_CREATED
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



    async def internal_alerts_refresh(self, event):
        """Revalida antes de emitir un aviso público sin datos sensibles."""

        if (
            not isinstance(event, dict)
            or set(event) != {"type", "delivery_id"}
            or event.get("type") != INTERNAL_ALERTS_REFRESH
        ):
            return

        delivery_id = event.get("delivery_id")

        # El publicador interno siempre envía un UUID canónico.
        if (
            not isinstance(delivery_id, str)
            or len(delivery_id) != 36
        ):
            return

        try:
            parsed_id = UUID(delivery_id)
        except ValueError:
            return

        if parsed_id.int == 0 or str(parsed_id) != delivery_id:
            return

        user = getattr(self, "messaging_user", None)
        recipient_id = getattr(user, "pk", None)

        if recipient_id is None:
            return

        try:
            authorized = await _authorize_alerts_refresh(
                delivery_id=delivery_id,
                recipient_id=recipient_id,
            )
        except Exception:
            # Un fallo al verificar autorización nunca concede acceso.
            await self.close(code=WS_CLOSE_SERVER_ERROR)
            return

        if not authorized:
            return

        # La compuerta de autorización ya fue liberada.
        # No se mantiene una transacción durante el envío WS.
        await self.send_json({
            "type": "alerts.refresh",
            "version": 1,
            "data": {},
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

        health_task = getattr(
            self,
            "_connection_health_task",
            None,
        )

        if health_task is not None:
            health_task.cancel()

        await self._discard_group_best_effort()
        await self._release_lease_best_effort()

    async def _discard_group_best_effort(
        self,
    ):
        if (
            not getattr(
                self,
                "_group_joined",
                False,
            )
            or not getattr(
                self,
                "messaging_group",
                None,
            )
        ):
            self._group_joined = False
            return

        try:
            await self.channel_layer.group_discard(
                self.messaging_group,
                self.channel_name,
            )
        except Exception:
            # Cleanup best-effort.
            pass
        finally:
            self._group_joined = False

    async def _release_lease_best_effort(
        self,
    ):
        lease = getattr(
            self,
            "messaging_lease",
            None,
        )

        if lease is None:
            return

        # Marcamos primero como liberado localmente para que
        # disconnect/reentradas no intenten liberarlo dos veces.
        self.messaging_lease = None

        try:
            await _release_connection_lease(
                lease
            )
        except Exception:
            # El TTL de Redis elimina residuos ante crash,
            # caída de Redis o fallo best-effort del disconnect.
            pass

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

        if text_data is not None:
            try:
                frame_size = len(
                    text_data.encode("utf-8")
                )
            except UnicodeEncodeError:
                await self.close(
                    code=WS_CLOSE_PROTOCOL_VIOLATION
                )
                return
        elif bytes_data is not None:
            frame_size = len(bytes_data)
        else:
            frame_size = 0

        if (
            frame_size
            > WS_MAX_INBOUND_FRAME_BYTES
        ):
            # RFC 6455: 1009 = Message Too Big.
            await self.close(
                code=WS_CLOSE_MESSAGE_TOO_BIG
            )
            return

        await self.close(
            code=WS_CLOSE_PROTOCOL_VIOLATION
        )

    async def _connection_health_loop(
        self,
    ):
        """
        Mantiene vivo el lease mientras el socket sea válido.

        M4.12.15 extenderá este mismo loop con continuidad de
        runtime/channel layer. No se crea un segundo heartbeat.
        """

        try:
            while True:
                await asyncio.sleep(
                    WS_CONNECTION_HEALTH_INTERVAL_SECONDS
                )

                lease = getattr(
                    self,
                    "messaging_lease",
                    None,
                )

                if lease is None:
                    await self.close(
                        code=(
                            WS_CLOSE_SERVICE_UNAVAILABLE
                        )
                    )
                    return

                try:
                    renewed = (
                        await _renew_connection_lease(
                            lease
                        )
                    )
                except Exception:
                    # Redis no disponible, configuración
                    # incoherente o estado de lease inválido:
                    # el socket no puede continuar de forma segura.
                    await self.close(
                        code=(
                            WS_CLOSE_SERVICE_UNAVAILABLE
                        )
                    )
                    return

                if not renewed:
                    # El script Redis ya elimina cualquier
                    # mitad superviviente y nunca recrea el lease.
                    self.messaging_lease = None

                    await self.close(
                        code=(
                            WS_CLOSE_SERVICE_UNAVAILABLE
                        )
                    )
                    return

                snapshot = getattr(
                    self,
                    "realtime_continuity",
                    None,
                )

                if snapshot is None:
                    await self.close(
                        code=(
                            WS_CLOSE_SERVICE_UNAVAILABLE
                        )
                    )
                    return

                try:
                    continuity_ok = (
                        await _check_realtime_continuity(
                            snapshot
                        )
                    )
                except WSContinuityUnavailableError:
                    continuity_ok = False

                if not continuity_ok:
                    await self.close(
                        code=(
                            WS_CLOSE_SERVICE_UNAVAILABLE
                        )
                    )
                    return

                # group_add es idempotente y renueva la
                # membresía/expiry del channel dentro del grupo.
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

        except asyncio.CancelledError:
            return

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
