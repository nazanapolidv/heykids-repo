"""M7.3: consulta y marcado de lectura de alertas.

Una concesión histórica no constituye autorización.
Todas las operaciones revalidan permisos bajo la compuerta global.
No se devuelve plaintext ni evidencia del mensaje.
"""

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from django.utils import timezone

from modules.alerts.models import AlertEvidence, AlertRecipient
from modules.alerts.recipient_services import (
    AlertRecipientStateError,
    _candidate_is_current,
    _child_remains_in_family,
    _complete_capture,
)
from modules.common.locking import authorization_transaction
from modules.families.models import Family, FamilyStatus


@dataclass(frozen=True)
class AuthorizedAlertSummary:
    alert_id: UUID
    subject_child_id: UUID
    conversation_id: UUID
    event_at: datetime
    granted_at: datetime
    read_at: datetime | None


def _authorized_grant(*, alert_id, guardian_id, for_update=False):
    """Validación interna. Debe ejecutarse bajo authorization_transaction."""

    if (
        not isinstance(alert_id, UUID)
        or not alert_id.int
        or not isinstance(guardian_id, UUID)
        or not guardian_id.int
    ):
        return None

    queryset = (
        AlertRecipient.objects
        .select_related(
            "alert__trigger_decision__conversation",
            "audience_candidate__guardian",
            "audience_candidate__guardian_relationship",
        )
        .filter(
            alert_id=alert_id,
            recipient_id=guardian_id,
            access_revoked_at__isnull=True,
        )
    )

    if for_update:
        queryset = queryset.select_for_update(of=("self",))

    grant = queryset.first()
    if grant is None:
        return None

    alert = grant.alert

    try:
        capture = _complete_capture(alert)
    except AlertRecipientStateError:
        return None

    if capture.family_id is None:
        return None

    family = (
        Family.objects.select_for_update()
        .filter(pk=capture.family_id)
        .first()
    )

    if family is None or family.status != FamilyStatus.ACTIVE:
        return None

    candidate = grant.audience_candidate

    if (
        candidate.capture_id != capture.pk
        or candidate.guardian_id != guardian_id
    ):
        return None

    if not _child_remains_in_family(
        alert.subject_child_id,
        capture.family_id,
    ):
        return None

    if not _candidate_is_current(
        candidate,
        capture.family_id,
        alert.subject_child_id,
    ):
        return None

    if not AlertEvidence.objects.filter(alert=alert).exists():
        return None

    return grant


def _summary(grant):
    alert = grant.alert

    return AuthorizedAlertSummary(
        alert_id=alert.pk,
        subject_child_id=alert.subject_child_id,
        conversation_id=alert.trigger_decision.conversation_id,
        event_at=alert.trigger_decision.created_at,
        granted_at=grant.granted_at,
        read_at=grant.read_at,
    )


def get_authorized_alert_summary(
    *,
    alert_id,
    guardian_id,
) -> AuthorizedAlertSummary | None:
    """Consulta individual, sin modificar el estado de lectura."""

    if not isinstance(alert_id, UUID) or not isinstance(guardian_id, UUID):
        return None

    with authorization_transaction():
        grant = _authorized_grant(
            alert_id=alert_id,
            guardian_id=guardian_id,
        )
        return _summary(grant) if grant is not None else None


def mark_alert_read(
    *,
    alert_id,
    guardian_id,
) -> AuthorizedAlertSummary | None:
    """Marca la primera lectura de forma atómica e idempotente.

    No permite escribir después de una revocación de tutela.
    Una alerta inaccesible produce None sin modificar sus datos.
    """

    if not isinstance(alert_id, UUID) or not isinstance(guardian_id, UUID):
        return None

    with authorization_transaction():
        grant = _authorized_grant(
            alert_id=alert_id,
            guardian_id=guardian_id,
            for_update=True,
        )

        if grant is None:
            return None

        if grant.read_at is None:
            grant.read_at = timezone.now()
            grant.save(update_fields=["read_at"])

        return _summary(grant)


def list_authorized_alert_summaries(
    *,
    guardian_id,
    limit=20,
    offset=0,
    subject_child_id=None,
):
    """Pagina exclusivamente sobre alertas autorizadas.

    Las concesiones históricas que hayan perdido autorización
    no cuentan para offset ni determinan next_offset.

    La validación y la construcción del resultado ocurren
    dentro de la misma compuerta transaccional.
    """

    if (
        not isinstance(guardian_id, UUID)
        or not guardian_id.int
        or (
            subject_child_id is not None
            and (
                not isinstance(subject_child_id, UUID)
                or not subject_child_id.int
            )
        )
        or not isinstance(limit, int)
        or isinstance(limit, bool)
        or not 1 <= limit <= 50
        or not isinstance(offset, int)
        or isinstance(offset, bool)
        or not 0 <= offset <= 10000
    ):
        return (), None

    with authorization_transaction():
        candidates_queryset = AlertRecipient.objects.filter(
            recipient_id=guardian_id,
            access_revoked_at__isnull=True,
        )

        if subject_child_id is not None:
            candidates_queryset = candidates_queryset.filter(
                alert__subject_child_id=subject_child_id,
            )

        candidates = (
            candidates_queryset
            .order_by(
                "-alert__trigger_decision__created_at",
                "-alert_id",
            )
            .values_list("alert_id", flat=True)
            .iterator(chunk_size=128)
        )

        results = []
        authorized_seen = 0

        for alert_id in candidates:
            grant = _authorized_grant(
                alert_id=alert_id,
                guardian_id=guardian_id,
            )

            if grant is None:
                continue

            # Offset sobre resultados autorizados, no grants.
            if authorized_seen < offset:
                authorized_seen += 1
                continue

            if len(results) < limit:
                results.append(_summary(grant))
                authorized_seen += 1
                continue

            # Se encontró otra alerta autorizada.
            # Solo ahora podemos anunciar otra página.
            return tuple(results), offset + limit

        return tuple(results), None
