"""
Infraestructura de idempotencia administrativa de Contacts M4.5.

Este modulo no implementa autorizaciones funcionales.
Las validaciones de dominio y los eventos de auditoria
corresponden a los servicios administrativos que lo utilizan.

Todas las operaciones nuevas y sus reintentos se procesan
dentro de la compuerta global de autorizacion.
"""

import hashlib
import json
import uuid

from django.utils import timezone

from modules.accounts.models import User, UserType
from modules.common.locking import authorization_transaction
from modules.contacts.models import AdultContactOperation
from modules.contacts.adult_models import AdultContactOperationStatus


class AdultOperationError(Exception):
    """Error de una operacion administrativa."""


class AdultOperationInvalidError(AdultOperationError):
    """Identificador o parametros de operacion invalidos."""


class AdultOperationConflictError(AdultOperationError):
    """UUID reutilizado con una operacion diferente."""


class AdultOperationReplayDeniedError(AdultOperationError):
    """El actor no conserva permisos para recuperar el resultado."""


class AdultOperationIncompleteError(AdultOperationError):
    """La operacion existente no posee un resultado confirmado."""


def _require_uuid(value, field_name):
    """
    Exige un UUID explicito.

    No genera identificadores automaticamente ni acepta
    valores ausentes o cadenas sin normalizar.
    """

    if not isinstance(value, uuid.UUID):
        raise AdultOperationInvalidError(
            f"{field_name} debe ser un UUID valido."
        )

    if value.int == 0:
        raise AdultOperationInvalidError(
            f"{field_name} no puede ser el UUID nulo."
        )

    return value


def _build_request_fingerprint(
    *,
    actor_id,
    child_id,
    adult_id,
    operation_type,
    parameters,
):
    """
    Calcula SHA-256 sobre el alcance completo de la operacion.

    Los parametros deben ser datos JSON canonizables,
    con claves de objeto de tipo string.

    No incluir secretos, tokens de autenticacion ni
    contenido de mensajes en los parametros.
    """

    if not isinstance(parameters, dict):
        raise AdultOperationInvalidError(
            "parameters debe ser un diccionario."
        )

    if not all(
        isinstance(key, str)
        for key in parameters
    ):
        raise AdultOperationInvalidError(
            "Las claves de parameters deben ser strings."
        )

    payload = {
        "actor_id": str(actor_id),
        "child_id": str(child_id),
        "adult_id": str(adult_id),
        "operation_type": operation_type,
        "parameters": parameters,
    }

    try:
        canonical = json.dumps(
            payload,
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
            allow_nan=False,
        )

    except (TypeError, ValueError, OverflowError) as exc:
        raise AdultOperationInvalidError(
            "Los parametros no son JSON canonizables."
        ) from exc

    return hashlib.sha256(
        canonical.encode("utf-8")
    ).hexdigest()


def execute_adult_contact_operation(
    *,
    operation_id,
    actor_id,
    child_id,
    adult_id,
    operation_type,
    parameters,
    authorize_replay,
    perform_new,
):
    """
    Ejecuta una operacion administrativa idempotente.

    Contrato de callbacks:

    authorize_replay(existing_operation):
        Debe comprobar los permisos ACTUALES de lectura
        sobre el resultado historico.
        Devuelve True exclusivamente cuando esta autorizado.

    perform_new(operation_id):
        Debe revalidar permisos vigentes, adquirir los bloqueos
        de negocio necesarios, aplicar la transicion administrativa
        y registrar su auditoria en la misma transaccion.

        Debe devolver el UUID del recurso resultante.

    Resultado:
        (result_reference, replayed)

    replayed=False:
        Se confirmo una nueva operacion.

    replayed=True:
        Se recupero un resultado historico sin repetir efectos.

    Este servicio no debe exponerse directamente como endpoint.
    """

    operation_id = _require_uuid(
        operation_id,
        "operation_id",
    )

    actor_id = _require_uuid(
        actor_id,
        "actor_id",
    )

    child_id = _require_uuid(
        child_id,
        "child_id",
    )

    adult_id = _require_uuid(
        adult_id,
        "adult_id",
    )

    if (
        not isinstance(operation_type, str)
        or not operation_type
        or operation_type != operation_type.strip()
        or len(operation_type) > 64
    ):
        raise AdultOperationInvalidError(
            "operation_type invalido."
        )

    if not callable(authorize_replay):
        raise AdultOperationInvalidError(
            "authorize_replay debe ser callable."
        )

    if not callable(perform_new):
        raise AdultOperationInvalidError(
            "perform_new debe ser callable."
        )

    fingerprint = _build_request_fingerprint(
        actor_id=actor_id,
        child_id=child_id,
        adult_id=adult_id,
        operation_type=operation_type,
        parameters=parameters,
    )

    # Debe ser la frontera transaccional EXTERIOR.
    # No se puede invocar desde otra transaction.atomic().
    #
    # authorization_transaction adquiere el advisory lock
    # global antes de cualquier bloqueo de negocio.

    with authorization_transaction():

        # Consultamos el estado actual del actor.
        # Nunca confiamos exclusivamente en una instancia
        # de User que podria estar desactualizada.

        actor_is_active = User.objects.filter(
            pk=actor_id,
            user_type=UserType.ADULT,
            is_active=True,
        ).exists()

        if not actor_is_active:
            raise AdultOperationReplayDeniedError(
                "El actor no posee una cuenta adulta activa."
            )

        # La compuerta compartida serializa las operaciones
        # administrativas que respetan este protocolo.
        #
        # El bloqueo de fila proporciona una proteccion
        # adicional sobre un registro ya existente.

        existing = (
            AdultContactOperation.objects
            .select_for_update()
            .filter(pk=operation_id)
            .first()
        )

        if existing is not None:

            # Un UUID pertenece a un unico actor, alcance,
            # tipo de operacion y conjunto de parametros.

            same_operation = (
                existing.actor_id == actor_id
                and existing.child_id == child_id
                and existing.adult_id == adult_id
                and existing.operation_type == operation_type
                and existing.request_fingerprint == fingerprint
            )

            if not same_operation:
                raise AdultOperationConflictError(
                    "El UUID ya pertenece a otra operacion."
                )

            # Un registro PENDING nunca puede recuperarse
            # como si la operacion estuviera completada.

            if (
                existing.status
                != AdultContactOperationStatus.COMPLETED
                or existing.completed_at is None
                or existing.result_reference is None
            ):
                raise AdultOperationIncompleteError(
                    "La operacion no tiene un resultado confirmado."
                )

            # Los permisos actuales de lectura son obligatorios.
            # Coincidir con el actor historico no es suficiente.

            if authorize_replay(existing) is not True:
                raise AdultOperationReplayDeniedError(
                    "El resultado historico no esta disponible."
                )

            return existing.result_reference, True

        # La solicitud es nueva.
        #
        # perform_new debe revalidar el dominio dentro
        # de esta transaccion, no antes de adquirir
        # authorization_transaction().
        #
        # Tambien debe registrar Audit dentro de esta
        # misma transaccion.

        result_reference = perform_new(operation_id)

        result_reference = _require_uuid(
            result_reference,
            "result_reference",
        )

        # El registro durable se inserta despues de que
        # perform_new haya terminado satisfactoriamente.
        #
        # Si esta escritura falla, la transaccion exterior
        # tambien revierte los cambios de negocio y Audit.

        AdultContactOperation.objects.create(
            id=operation_id,
            actor_id=actor_id,
            child_id=child_id,
            adult_id=adult_id,
            operation_type=operation_type,
            request_fingerprint=fingerprint,
            status=AdultContactOperationStatus.COMPLETED,
            result_reference=result_reference,
            completed_at=timezone.now(),
        )

        return result_reference, False
