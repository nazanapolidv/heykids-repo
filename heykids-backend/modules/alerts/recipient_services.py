"""M7.2: selección interna de destinatarios de alertas.

Una captura histórica nunca es autorización de lectura.
Este servicio tampoco implementa la autorización de lectura:
esa operación deberá revalidar permisos vigentes.

Todas las escrituras ocurren bajo la compuerta global compartida
con Families, Contacts y Messaging.
"""

from dataclasses import dataclass
from uuid import UUID

from django.utils import timezone

from modules.accounts.models import User, UserType
from modules.alerts.models import (
    AUDIENCE_CAPTURE_VERSION,
    Alert,
    AlertAudienceAtEvent,
    AlertAudienceCapture,
    AlertEvidence,
    AlertRecipient,
    AlertDelivery,
    AlertDeliveryChannel,
    AlertDeliveryErrorCode,
    AlertDeliveryStatus,
)
from modules.common.locking import authorization_transaction
from modules.families.models import (
    Family,
    FamilyMembership,
    FamilyStatus,
    GuardianRelationship,
    MembershipStatus,
    RelationshipStatus,
)
from modules.messaging.models import ConversationType


class AlertRecipientStateError(Exception):
    """La evidencia histórica o la asociación de datos es inconsistente."""


@dataclass(frozen=True)
class AlertRecipientSelectionResult:
    alert_id: UUID
    created: int
    revoked: int
    active_recipient_ids: tuple[UUID, ...]


def _expected_subjects(conversation):
    if conversation.conversation_type == ConversationType.CHILD_CHILD:
        if conversation.pair_id is None:
            raise AlertRecipientStateError("Conversación sin ContactPair.")
        subjects = (
            conversation.pair.child_a_id,
            conversation.pair.child_b_id,
        )
    elif conversation.conversation_type == ConversationType.CHILD_ADULT:
        if conversation.child_id is None or conversation.adult_id is None:
            raise AlertRecipientStateError("Conversación incompleta.")
        subjects = (conversation.child_id,)
    else:
        raise AlertRecipientStateError("Tipo de conversación desconocido.")

    if any(subject is None for subject in subjects):
        raise AlertRecipientStateError("Sujetos incompletos.")
    if len(set(subjects)) != len(subjects):
        raise AlertRecipientStateError("Sujetos duplicados.")

    return set(subjects)


def _complete_capture(alert):
    decision = alert.trigger_decision
    subjects = _expected_subjects(decision.conversation)

    if alert.subject_child_id not in subjects:
        raise AlertRecipientStateError("La alerta no pertenece al diálogo.")

    captures = list(
        AlertAudienceCapture.objects.filter(
            moderation_decision_id=decision.pk,
        )
    )

    if {capture.subject_child_id for capture in captures} != subjects:
        raise AlertRecipientStateError("Capturas históricas incompletas.")

    if len(captures) != len(subjects):
        raise AlertRecipientStateError("Capturas históricas ambiguas.")

    if any(
        capture.completed_at is None
        or capture.capture_version != AUDIENCE_CAPTURE_VERSION
        for capture in captures
    ):
        raise AlertRecipientStateError("Captura incompleta o incompatible.")

    return next(
        capture
        for capture in captures
        if capture.subject_child_id == alert.subject_child_id
    )


def _child_remains_in_family(child_id, family_id):
    if not User.objects.filter(
        pk=child_id,
        user_type=UserType.CHILD,
        is_active=True,
    ).exists():
        return False

    active_families = list(
        FamilyMembership.objects.filter(
            user_id=child_id,
            status=MembershipStatus.ACTIVE,
            family__status=FamilyStatus.ACTIVE,
        )
        .values_list("family_id", flat=True)
        .distinct()[:2]
    )
    return active_families == [family_id]


def _candidate_is_current(candidate, family_id, child_id):
    guardian = candidate.guardian
    relationship = candidate.guardian_relationship

    if (
        guardian.user_type != UserType.ADULT
        or not guardian.is_active
        or relationship.pk != candidate.guardian_relationship_id
        or relationship.guardian_id != guardian.pk
        or relationship.child_id != child_id
        or relationship.family_id != family_id
        or relationship.status != RelationshipStatus.ACTIVE
        or relationship.revoked_at is not None
    ):
        return False

    if not FamilyMembership.objects.filter(
        family_id=family_id,
        user_id=guardian.pk,
        status=MembershipStatus.ACTIVE,
    ).exists():
        return False

    return GuardianRelationship.objects.filter(
        pk=relationship.pk,
        guardian_id=guardian.pk,
        child_id=child_id,
        family_id=family_id,
        status=RelationshipStatus.ACTIVE,
        revoked_at__isnull=True,
    ).exists()



def _sync_alert_delivery_outbox(*, alert_id, active_recipient_ids):
    """Sincroniza la outbox dentro de la transacción de selección.

    El llamador debe sostener authorization_transaction().
    Nunca reactiva trabajos terminales ni concesiones revocadas.
    """

    active_ids = set(active_recipient_ids)

    grants = (
        AlertRecipient.objects.select_for_update()
        .filter(alert_id=alert_id)
        .order_by("pk")
    )

    for grant in grants:
        if (
            grant.recipient_id in active_ids
            and grant.access_revoked_at is None
        ):
            AlertDelivery.objects.get_or_create(
                recipient_grant=grant,
                channel=AlertDeliveryChannel.WS_REFRESH,
            )
            continue

        # La pérdida de autorización cancela los trabajos
        # pendientes, los reintentos y los leases activos.
        # No se altera el historial de estados terminales.
        AlertDelivery.objects.filter(
            recipient_grant=grant,
            channel=AlertDeliveryChannel.WS_REFRESH,
            status__in=(
                AlertDeliveryStatus.PENDING,
                AlertDeliveryStatus.RETRY,
                AlertDeliveryStatus.PROCESSING,
            ),
        ).update(
            status=AlertDeliveryStatus.CANCELLED,
            next_attempt_at=None,
            lease_token=None,
            lease_until=None,
            last_error_code=(
                AlertDeliveryErrorCode.AUTHORIZATION_LOST
            ),
            updated_at=timezone.now(),
        )


def select_alert_recipients(*, alert_id) -> AlertRecipientSelectionResult:
    """Materializa grants sin convertirlos en permisos de lectura.

    - Sin captura histórica completa: error y rollback.
    - Sin tutela vigente: no se crea grant.
    - Grants previamente revocados: nunca se reactivan.
    - Grants existentes que pierden elegibilidad: se revocan.
    - R-04: incluir a todo tutor histórico aún elegible.
    - No reconstruir la captura durante reconciliaciones.
    """

    with authorization_transaction():
        alert = Alert.objects.select_for_update().get(pk=alert_id)

        if not AlertEvidence.objects.filter(alert=alert).exists():
            raise AlertRecipientStateError("Alerta sin evidencia.")

        capture = _complete_capture(alert)
        family_id = capture.family_id
        child_id = alert.subject_child_id

        candidates = list(
            AlertAudienceAtEvent.objects.filter(capture=capture)
            .select_related("guardian", "guardian_relationship")
            .order_by("guardian_id")
        )

        candidates_by_guardian = {}
        for candidate in candidates:
            relationship = candidate.guardian_relationship

            if (
                candidate.guardian_id in candidates_by_guardian
                or relationship.guardian_id != candidate.guardian_id
                or relationship.child_id != child_id
                or relationship.family_id != family_id
            ):
                raise AlertRecipientStateError(
                    "Candidato histórico inconsistente."
                )

            candidates_by_guardian[candidate.guardian_id] = candidate

        family_active = False
        if family_id is not None:
            family = Family.objects.select_for_update().get(
                pk=family_id
            )
            family_active = family.status == FamilyStatus.ACTIVE

        child_eligible = (
            family_active
            and _child_remains_in_family(child_id, family_id)
        )

        eligible = {
            candidate.guardian_id: candidate
            for candidate in candidates
            if child_eligible
            and _candidate_is_current(
                candidate, family_id, child_id
            )
        }

        existing = {
            grant.recipient_id: grant
            for grant in AlertRecipient.objects.select_for_update()
            .filter(alert=alert)
        }

        for guardian_id, grant in existing.items():
            candidate = candidates_by_guardian.get(guardian_id)
            if (
                candidate is None
                or grant.audience_candidate_id != candidate.pk
            ):
                raise AlertRecipientStateError(
                    "Concesión histórica inconsistente."
                )

        created = 0
        revoked = 0
        active_ids = []

        for guardian_id, grant in existing.items():
            if guardian_id not in eligible:
                if grant.access_revoked_at is None:
                    grant.access_revoked_at = timezone.now()
                    grant.save(update_fields=["access_revoked_at"])
                    revoked += 1
            elif grant.access_revoked_at is None:
                active_ids.append(guardian_id)

        for guardian_id, candidate in eligible.items():
            if guardian_id in existing:
                # Una concesión revocada nunca se reactiva.
                continue

            grant = AlertRecipient(
                alert=alert,
                recipient_id=guardian_id,
                audience_candidate=candidate,
            )
            grant.full_clean()
            grant.save()
            created += 1
            active_ids.append(guardian_id)

        # Grant y trabajo durable se confirman juntos.
        # Ante un error se revierten ambas escrituras.
        _sync_alert_delivery_outbox(
            alert_id=alert.pk,
            active_recipient_ids=active_ids,
        )

        return AlertRecipientSelectionResult(
            alert_id=alert.pk,
            created=created,
            revoked=revoked,
            active_recipient_ids=tuple(
                sorted(active_ids, key=str)
            ),
        )
