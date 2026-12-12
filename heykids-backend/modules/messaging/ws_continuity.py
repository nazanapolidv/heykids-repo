"""
Continuidad del plano realtime de Messaging.

El Channel Layer utiliza Redis DB0 como transporte efímero.
PostgreSQL continúa siendo la fuente durable y autoritativa.

Este módulo permite detectar si un socket WebSocket continúa
perteneciendo a la misma generación lógica de Redis/Channels
en la que fue aceptado.

Se observan dos señales:

- Redis run_id:
    cambia cuando cambia/reinicia la instancia Redis.

- logical epoch:
    desaparece o cambia cuando se pierde/resetear el estado
    lógico de DB0 aunque el proceso Redis siga siendo el mismo.

Un socket ya abierto nunca recrea un epoch perdido.
Debe cerrar y permitir que el cliente reconecte + haga catch-up.
"""

import secrets
from dataclasses import dataclass
from functools import lru_cache

from django.conf import settings

from redis import Redis
from modules.common.redis_policy import (
    sync_redis_options,
    validate_redis_url,
)
from redis.exceptions import RedisError


WS_CONTINUITY_EPOCH_KEY = (
    "heykids:messaging:ws-continuity:v1:epoch"
)

WS_CONTINUITY_EPOCH_BYTES = 32


class WSContinuityError(Exception):
    """
    Error base de continuidad realtime.
    """


class WSContinuityUnavailableError(
    WSContinuityError
):
    """
    No fue posible determinar de forma segura
    la continuidad del plano realtime.
    """


@dataclass(frozen=True)
class WSContinuitySnapshot:
    """
    Generación realtime observada al aceptar el socket.
    """

    run_id: str
    epoch: str


@lru_cache(maxsize=4)
def _redis_client(url):
    return Redis.from_url(
        validate_redis_url(url),
        **sync_redis_options(),
    )


def _read_run_id(client):
    """
    Lee y valida la identidad del proceso Redis.
    """

    info = client.info("server")

    if not isinstance(info, dict):
        raise WSContinuityUnavailableError(
            "Respuesta Redis INFO inválida."
        )

    run_id = info.get("run_id")

    if (
        not isinstance(run_id, str)
        or not run_id
    ):
        raise WSContinuityUnavailableError(
            "Redis no informó run_id válido."
        )

    return run_id


def establish_ws_continuity():
    """
    Obtiene el baseline de continuidad para una conexión nueva.

    Si todavía no existe logical epoch:
        lo crea mediante SET NX.

    Si ya existe:
        reutiliza el vigente.

    El run_id se lee antes y después de resolver el epoch para
    evitar aceptar un baseline atravesado por un restart/failover.
    """

    candidate_epoch = secrets.token_urlsafe(
        WS_CONTINUITY_EPOCH_BYTES
    )

    try:
        client = _redis_client(
            settings.CHANNEL_LAYER_REDIS_URL
        )

        run_id_before = _read_run_id(
            client
        )

        client.set(
            WS_CONTINUITY_EPOCH_KEY,
            candidate_epoch,
            nx=True,
        )

        epoch = client.get(
            WS_CONTINUITY_EPOCH_KEY
        )

        run_id_after = _read_run_id(
            client
        )

    except RedisError as exc:
        raise WSContinuityUnavailableError(
            "Continuidad realtime no disponible."
        ) from exc

    if run_id_before != run_id_after:
        raise WSContinuityUnavailableError(
            "Redis cambió durante el establecimiento "
            "de continuidad realtime."
        )

    if (
        not isinstance(epoch, str)
        or not epoch
    ):
        raise WSContinuityUnavailableError(
            "Logical epoch realtime inválido."
        )

    return WSContinuitySnapshot(
        run_id=run_id_before,
        epoch=epoch,
    )


def check_ws_continuity(
    *,
    snapshot,
):
    """
    Verifica que un socket siga en su generación original.

    True:
        mismo run_id + mismo logical epoch.

    False:
        restart/failover, epoch perdido, epoch cambiado
        o cambio de run_id durante la propia observación.

    Importante:
        esta operación nunca crea ni repara el epoch.
    """

    if not isinstance(
        snapshot,
        WSContinuitySnapshot,
    ):
        raise WSContinuityUnavailableError(
            "Snapshot realtime inválido."
        )

    try:
        client = _redis_client(
            settings.CHANNEL_LAYER_REDIS_URL
        )

        run_id_before = _read_run_id(
            client
        )

        epoch = client.get(
            WS_CONTINUITY_EPOCH_KEY
        )

        run_id_after = _read_run_id(
            client
        )

    except RedisError as exc:
        raise WSContinuityUnavailableError(
            "Continuidad realtime no disponible."
        ) from exc

    if run_id_before != run_id_after:
        return False

    if run_id_before != snapshot.run_id:
        return False

    if (
        not isinstance(epoch, str)
        or not epoch
    ):
        return False

    if epoch != snapshot.epoch:
        return False

    return True
