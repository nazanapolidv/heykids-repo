"""Contrato de continuidad de tutela para las operaciones ordinarias de Families.

Debe evaluarse dentro de family_authorization_transaction() y antes de mutar
la tutela o la membresía del adulto que sale. No concede ni renueva gracia.
"""

from modules.accounts.models import UserType
from .exceptions import GuardianMinimumRequiredError
from .models import (
    FamilyMembership, MembershipStatus, GuardianRelationship,
    RelationshipStatus, GuardianRole,
)


def require_ordinary_guardian_continuity(*, family_id, child_id, departing_guardian_id):
    """Exige dos adultos elegibles distintos, incluyendo exactamente un PRIMARY,
    tras retirar el adulto indicado. Falla en cerrado ante contexto incompleto.
    La compuerta exterior serializa esta lectura con los cambios de tutela.
    """
    active_child = FamilyMembership.objects.filter(
        family_id=family_id, user_id=child_id,
        status=MembershipStatus.ACTIVE,
        user__user_type=UserType.CHILD,
        user__is_active=True,
        family__status='ACTIVE',
    ).exists()
    if not active_child:
        raise GuardianMinimumRequiredError()

    eligible = list(
        GuardianRelationship.objects.filter(
            family_id=family_id, child_id=child_id,
            status=RelationshipStatus.ACTIVE,
            guardian__user_type=UserType.ADULT,
            guardian__is_active=True,
            guardian__family_memberships__family_id=family_id,
            guardian__family_memberships__status=MembershipStatus.ACTIVE,
        ).values_list('guardian_id', 'role').distinct()
    )
    remaining = {guardian for guardian, _ in eligible if guardian != departing_guardian_id}
    primaries = {guardian for guardian, role in eligible
                 if role == GuardianRole.PRIMARY and guardian != departing_guardian_id}
    if len(remaining) < 2 or len(primaries) != 1:
        raise GuardianMinimumRequiredError()
