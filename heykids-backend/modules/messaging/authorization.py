"""M4.5: resolución de autorización *actual*, separada de la historia cifrada.

Contrato: consultar exclusivamente dentro de authorization_transaction() cuando
la decisión habilita un SEND/resolve/realtime. No publicar este selector como API.
La representación persistente de conversaciones adulto-menor se incorpora en M4.5.17B.
"""
from dataclasses import dataclass
from uuid import UUID

from django.utils import timezone

from modules.accounts.models import User, UserType
from modules.contacts.adult_models import (
    AdultCommunicationRestriction,
    AdultContactRelationship,
    AdultContactRelationshipStatus,
)
from modules.contacts.services import get_current_communication_relationship
from modules.families.models import (
    FamilyMembership, FamilyStatus, GuardianGraceStatus,
    GuardianRelationship, GuardianReplacementGrace, GuardianRole,
    MembershipStatus, RelationshipStatus,
)


@dataclass(frozen=True)
class CurrentCommunicationAuthorization:
    conversation_type: str
    authorization_type: str
    relationship_id: UUID
    child_id: UUID
    counterpart_id: UUID
    family_id: UUID | None = None


def _active_family_id(child_id):
    """Exactamente una familia y membresía activa del menor."""
    ids = list(FamilyMembership.objects.filter(
        user_id=child_id, user__user_type=UserType.CHILD,
        user__is_active=True, status=MembershipStatus.ACTIVE,
        family__status=FamilyStatus.ACTIVE,
    ).values_list('family_id', flat=True).distinct()[:2])
    return ids[0] if len(ids) == 1 else None


def _guardians(child_id, family_id):
    """Tutelas vigentes de adultos miembros y activos (sin duplicar por joins)."""
    if family_id is None:
        return []
    return list(GuardianRelationship.objects.filter(
        child_id=child_id, family_id=family_id,
        status=RelationshipStatus.ACTIVE,
        guardian__user_type=UserType.ADULT,
        guardian__is_active=True,
        guardian__family_memberships__family_id=family_id,
        guardian__family_memberships__status=MembershipStatus.ACTIVE,
    ).distinct().order_by('created_at', 'id'))


def current_child_eligibility(*, child_id, now=None):
    """(family_id, eligible) para comunicación ordinaria; no habilita altas ADD.

    La gracia exige un tutor elegible PRIMARY, una única concesión ACTIVE,
    familia coincidente y límite temporal estricto [started_at, expires_at).
    """
    family_id = _active_family_id(child_id)
    if family_id is None:
        return None, False
    guardians = _guardians(child_id, family_id)
    primaries = {g.guardian_id for g in guardians if g.role == GuardianRole.PRIMARY}
    secondaries = {g.guardian_id for g in guardians if g.role == GuardianRole.SECONDARY}
    if len(primaries) == 1 and any(p != s for p in primaries for s in secondaries):
        return family_id, True
    if len(primaries) != 1 or len({g.guardian_id for g in guardians}) != 1:
        return family_id, False
    current_time = now if now is not None else timezone.now()
    grace = GuardianReplacementGrace.objects.filter(
        child_id=child_id, family_id=family_id,
        status=GuardianGraceStatus.ACTIVE,
        started_at__lte=current_time, expires_at__gt=current_time,
    ).first()
    return family_id, grace is not None


def current_communication_authorization(*, child_id, counterpart_id, now=None):
    """Resuelve autorización efectiva de forma fail-closed, sin mutar el DB.

    La precedencia de una restricción persistente sobre una tutela paralela
    es obligatoria. Una suspensión del contacto adulto paralela se trata
    conservadoramente como veto de nuevos envíos hasta resolver su semántica.
    """
    if child_id == counterpart_id:
        return None
    child = User.objects.filter(
        pk=child_id, user_type=UserType.CHILD, is_active=True,
    ).first()
    counterpart = User.objects.filter(pk=counterpart_id, is_active=True).first()
    if child is None or counterpart is None:
        return None

    family_id = _active_family_id(child.pk)
    if family_id is None:
        return None

    if counterpart.user_type == UserType.CHILD:
        other_family, other_eligible = current_child_eligibility(
            child_id=counterpart.pk, now=now,
        )
        _, own_eligible = current_child_eligibility(child_id=child.pk, now=now)
        if not (own_eligible and other_eligible and other_family is not None):
            return None
        relationship = get_current_communication_relationship(
            child_a=child, child_b=counterpart,
        )
        if relationship is None:
            return None
        return CurrentCommunicationAuthorization(
            'CHILD_CHILD', 'CONTACT_RELATIONSHIP', relationship.pk,
            child.pk, counterpart.pk, family_id,
        )

    if counterpart.user_type != UserType.ADULT:
        return None
    if AdultCommunicationRestriction.objects.filter(
        child_id=child.pk, adult_id=counterpart.pk, resolved_at__isnull=True,
    ).exists():
        return None

    # Nunca convertir una suspensión administrativa en un permiso alternativo.
    if AdultContactRelationship.objects.filter(
        child_id=child.pk, adult_id=counterpart.pk,
        status=AdultContactRelationshipStatus.SUSPENDED,
    ).exists():
        return None

    matching_guardians = [g for g in _guardians(child.pk, family_id)
                          if g.guardian_id == counterpart.pk]
    if len(matching_guardians) == 1:
        return CurrentCommunicationAuthorization(
            'CHILD_GUARDIAN', 'GUARDIAN_RELATIONSHIP',
            matching_guardians[0].pk, child.pk, counterpart.pk, family_id,
        )
    if matching_guardians:
        return None

    _, eligible = current_child_eligibility(child_id=child.pk, now=now)
    if not eligible:
        return None
    relationships = list(AdultContactRelationship.objects.filter(
        child_id=child.pk, adult_id=counterpart.pk,
        status=AdultContactRelationshipStatus.ACTIVE,
    ).order_by('pk')[:2])
    if len(relationships) != 1:
        return None
    return CurrentCommunicationAuthorization(
        'CHILD_AUTHORIZED_ADULT', 'ADULT_CONTACT_RELATIONSHIP',
        relationships[0].pk, child.pk, counterpart.pk, family_id,
    )
