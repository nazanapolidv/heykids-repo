from django.db.models import QuerySet
from django.utils import timezone

from modules.accounts.models import User, UserType

from .models import (
    Family,
    FamilyMembership,
    FamilyStatus,
    GuardianInvitation,
    GuardianRelationship,
    GuardianRole,
    InvitationStatus,
    MembershipStatus,
    RelationshipStatus,
)

def list_families_for_adult(
    *,
    user: User,
    include_archived: bool = False,
) -> QuerySet[Family]:
    """
    Devuelve las Families a las que pertenece un adulto.

    Por defecto solo incluye Families ACTIVE. Las archivadas pueden
    recuperarse para vistas históricas mediante include_archived=True.
    """

    if (
        user.user_type != UserType.ADULT
        or not user.is_active
    ):
        return Family.objects.none()

    queryset = Family.objects.filter(
        memberships__user=user,
        memberships__status=MembershipStatus.ACTIVE,
    )

    if not include_archived:
        queryset = queryset.filter(
            status=FamilyStatus.ACTIVE,
        )

    return queryset.distinct().order_by("created_at")


def get_family_for_active_member(
    *,
    family_id,
    user: User,
) -> Family | None:
    """
    Obtiene una Family solo si el adulto posee una Membership ACTIVE.

    Devuelve None tanto si la Family no existe como si está fuera del
    alcance del usuario. Esto facilita una respuesta fail-closed.
    """

    if (
        user.user_type != UserType.ADULT
        or not user.is_active
    ):
        return None

    return (
        Family.objects.filter(
            pk=family_id,
            memberships__user=user,
            memberships__status=MembershipStatus.ACTIVE,
        )
        .distinct()
        .first()
    )


def list_children_for_guardian(
    *,
    family: Family,
    guardian: User,
) -> QuerySet[User]:
    """
    Devuelve únicamente los CHILD de una Family sobre los que el
    adulto posee una GuardianRelationship ACTIVE.

    Una FamilyMembership por sí sola no otorga visibilidad sobre
    todos los menores de la Family.
    """

    if (
        guardian.user_type != UserType.ADULT
        or not guardian.is_active
    ):
        return User.objects.none()

    guardian_is_active_member = FamilyMembership.objects.filter(
        family=family,
        user=guardian,
        status=MembershipStatus.ACTIVE,
    ).exists()

    if not guardian_is_active_member:
        return User.objects.none()

    return (
        User.objects.filter(
            user_type=UserType.CHILD,
            family_memberships__family=family,
            family_memberships__status=MembershipStatus.ACTIVE,
            guardian_relationships_as_child__family=family,
            guardian_relationships_as_child__guardian=guardian,
            guardian_relationships_as_child__status=RelationshipStatus.ACTIVE,
        )
        .distinct()
        .order_by("alias")
    )

def get_child_for_guardian(
    *,
    family: Family,
    child_id,
    guardian: User,
) -> User | None:
    """
    Obtiene un CHILD únicamente cuando el adulto mantiene tanto
    Membership ACTIVE como GuardianRelationship ACTIVE dentro de
    la misma Family.

    Devuelve None para recursos inexistentes o fuera del alcance,
    facilitando semántica fail-closed.
    """

    if (
        guardian.user_type != UserType.ADULT
        or not guardian.is_active
    ):
        return None

    guardian_is_active_member = FamilyMembership.objects.filter(
        family=family,
        user=guardian,
        status=MembershipStatus.ACTIVE,
    ).exists()

    if not guardian_is_active_member:
        return None

    return (
        User.objects.filter(
            pk=child_id,
            user_type=UserType.CHILD,
            family_memberships__family=family,
            family_memberships__status=MembershipStatus.ACTIVE,
            guardian_relationships_as_child__family=family,
            guardian_relationships_as_child__guardian=guardian,
            guardian_relationships_as_child__status=RelationshipStatus.ACTIVE,
        )
        .distinct()
        .first()
    )

def list_guardians_for_child(
    *,
    family: Family,
    child: User,
    requester: User,
) -> QuerySet[GuardianRelationship]:
    """
    Lista las tutelas ACTIVE de un CHILD.

    Solo un adulto que sea miembro activo de la Family y tutor activo
    del mismo CHILD puede acceder a esta información.
    """

    if (
        requester.user_type != UserType.ADULT
        or not requester.is_active
    ):
        return GuardianRelationship.objects.none()

    requester_is_active_member = FamilyMembership.objects.filter(
        family=family,
        user=requester,
        status=MembershipStatus.ACTIVE,
    ).exists()

    if not requester_is_active_member:
        return GuardianRelationship.objects.none()

    requester_is_active_guardian = GuardianRelationship.objects.filter(
        family=family,
        guardian=requester,
        child=child,
        status=RelationshipStatus.ACTIVE,
    ).exists()

    if not requester_is_active_guardian:
        return GuardianRelationship.objects.none()

    child_is_active_member = FamilyMembership.objects.filter(
        family=family,
        user=child,
        status=MembershipStatus.ACTIVE,
    ).exists()

    if not child_is_active_member:
        return GuardianRelationship.objects.none()

    return (
        GuardianRelationship.objects.filter(
            family=family,
            child=child,
            status=RelationshipStatus.ACTIVE,
            guardian__family_memberships__family=family,
            guardian__family_memberships__status=MembershipStatus.ACTIVE,
        )
        .select_related("guardian")
        .distinct()
        .order_by("created_at")
    )

def list_pending_guardian_invitations_for_child(
    *,
    family: Family,
    child: User,
    requester: User,
) -> QuerySet[GuardianInvitation]:
    """
    Lista las invitaciones PENDING y todavía vigentes de un CHILD.

    Solo el PRIMARY activo actual del menor puede consultar este
    conjunto, ya que también es quien posee autoridad para gestionar
    y cancelar estas invitaciones.

    Las invitaciones vencidas se consideran no accionables y no se
    incluyen, pero este selector no modifica su estado persistido.
    """

    if (
        requester.user_type != UserType.ADULT
        or not requester.is_active
    ):
        return GuardianInvitation.objects.none()

    requester_is_active_member = FamilyMembership.objects.filter(
        family=family,
        user=requester,
        status=MembershipStatus.ACTIVE,
    ).exists()

    if not requester_is_active_member:
        return GuardianInvitation.objects.none()

    child_is_active_member = FamilyMembership.objects.filter(
        family=family,
        user=child,
        status=MembershipStatus.ACTIVE,
        user__user_type=UserType.CHILD,
    ).exists()

    if not child_is_active_member:
        return GuardianInvitation.objects.none()

    requester_is_current_primary = GuardianRelationship.objects.filter(
        family=family,
        guardian=requester,
        child=child,
        role=GuardianRole.PRIMARY,
        status=RelationshipStatus.ACTIVE,
    ).exists()

    if not requester_is_current_primary:
        return GuardianInvitation.objects.none()

    return (
        GuardianInvitation.objects.filter(
            family=family,
            child=child,
            status=InvitationStatus.PENDING,
            expires_at__gt=timezone.now(),
        )
        .select_related(
            "invitee",
            "invited_by",
            "child",
        )
        .order_by("created_at")
    )

def list_received_pending_guardian_invitations(
    *,
    invitee: User,
) -> QuerySet[GuardianInvitation]:
    """
    Lista las invitaciones de tutor recibidas por un adulto que siguen
    PENDING y no han vencido.

    Este selector es de solo lectura: una invitación vencida queda
    excluida del resultado, pero no se persiste como EXPIRED aquí.
    """

    if (
        invitee.user_type != UserType.ADULT
        or not invitee.is_active
    ):
        return GuardianInvitation.objects.none()

    return (
        GuardianInvitation.objects.filter(
            invitee=invitee,
            status=InvitationStatus.PENDING,
            expires_at__gt=timezone.now(),
            family__status=FamilyStatus.ACTIVE,
        )
        .select_related(
            "family",
            "child",
            "invited_by",
        )
        .order_by("created_at")
    )

def get_received_guardian_invitation(
    *,
    invitation_id,
    invitee: User,
) -> GuardianInvitation | None:
    """
    Obtiene una invitación únicamente si pertenece al adulto indicado.

    No exige que siga PENDING ni vigente porque los servicios de
    accept/reject deben poder distinguir entre ACCEPTED, REJECTED,
    EXPIRED, etc.
    """

    if (
        invitee.user_type != UserType.ADULT
        or not invitee.is_active
    ):
        return None

    return (
        GuardianInvitation.objects
        .select_related(
            "family",
            "child",
            "invited_by",
            "invitee",
        )
        .filter(
            pk=invitation_id,
            invitee=invitee,
        )
        .first()
    )

def get_guardian_relationship_for_child(
    *,
    family: Family,
    child: User,
    relationship_id,
) -> GuardianRelationship | None:
    """
    Obtiene una GuardianRelationship únicamente cuando pertenece
    a la Family y al CHILD indicados.

    No filtra por role ni status: esas reglas corresponden al
    servicio de dominio que ejecutará la acción.

    Devuelve None para relaciones inexistentes o pertenecientes
    a otro contexto, permitiendo semántica fail-closed.
    """

    return (
        GuardianRelationship.objects
        .select_related("guardian")
        .filter(
            pk=relationship_id,
            family=family,
            child=child,
        )
        .first()
    )

def get_guardian_invitation_for_active_member(
    *,
    invitation_id,
    user: User,
) -> GuardianInvitation | None:
    """
    Obtiene una invitación únicamente si el adulto pertenece
    actualmente a la Family de la invitación.

    No exige que el usuario sea PRIMARY ni que la invitación esté
    PENDING. Esas reglas pertenecen al servicio de cancelación.

    Un adulto ajeno a la Family recibe None, preservando semántica
    fail-closed.
    """

    if (
        user.user_type != UserType.ADULT
        or not user.is_active
    ):
        return None

    return (
        GuardianInvitation.objects
        .select_related(
            "family",
            "child",
            "invited_by",
            "invitee",
        )
        .filter(
            pk=invitation_id,
            family__memberships__user=user,
            family__memberships__status=MembershipStatus.ACTIVE,
        )
        .distinct()
        .first()
    )

def is_current_primary_guardian(
    *,
    family: Family,
    child: User,
    guardian: User,
) -> bool:
    """
    Indica si el adulto mantiene actualmente la tutela PRIMARY
    activa del CHILD dentro de la Family.
    """

    if (
        guardian.user_type != UserType.ADULT
        or not guardian.is_active
    ):
        return False

    return GuardianRelationship.objects.filter(
        family=family,
        guardian=guardian,
        child=child,
        role=GuardianRole.PRIMARY,
        status=RelationshipStatus.ACTIVE,
    ).exists()