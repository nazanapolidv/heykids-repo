from uuid import UUID

from django.db import connection

from modules.audit.models import AuditEvent


def record_audit_event(
    *,
    operation_id: UUID,
    actor_id: UUID,
    event_type: str,
    resource_type: str,
    resource_id: UUID,
    child_id: UUID | None = None,
    adult_id: UUID | None = None,
    metadata: dict | None = None,
) -> AuditEvent:
    """
    Registra un evento dentro de una transaccion existente.

    El servicio invocante debe adquirir previamente
    authorization_transaction() cuando el evento
    corresponda a una modificacion de autorizaciones.

    El evento participa de la misma transaccion
    que los cambios administrativos.
    """

    if not connection.in_atomic_block:
        raise RuntimeError(
            "AuditEvent requiere una transaccion activa."
        )

    return AuditEvent.objects.create(
        operation_id=operation_id,
        actor_id=actor_id,
        event_type=event_type,
        resource_type=resource_type,
        resource_id=resource_id,
        child_id=child_id,
        adult_id=adult_id,
        metadata=metadata if metadata is not None else {},
    )
