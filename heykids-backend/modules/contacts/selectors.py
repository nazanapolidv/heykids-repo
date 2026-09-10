from django.db.models import Exists, OuterRef, Q, QuerySet
from django.utils import timezone

from uuid import UUID

from modules.accounts.models import User, UserType
from modules.accounts.validators import normalize_alias
from modules.contacts.models import (
    ContactBlock,
    ContactApproval,
    ContactApprovalDecision,
    ContactRequestStatus,
    ContactDiscoveryToken,
    ContactRelationship,
    ContactRelationshipStatus,
    ContactRequest,
    DiscoveryTokenStatus,
)

from modules.families.models import (
    FamilyMembership,
    FamilyStatus,
    GuardianRelationship,
    GuardianRole,
    MembershipStatus,
    RelationshipStatus as GuardianRelationshipStatus,
)


def _is_active_child(user: User) -> bool:
    """
    Indica si el usuario puede operar como CHILD activo
    dentro de los selectors de Contacts.
    """

    return (
        user.user_type == UserType.CHILD
        and user.is_active
    )


def get_discoverable_child_by_alias(
    *,
    alias: str,
) -> User | None:
    """
    Obtiene un CHILD activo mediante coincidencia exacta de alias.

    El alias se normaliza utilizando el contrato central de Accounts.
    No realiza búsquedas parciales, fuzzy ni directorios públicos.
    """

    normalized_alias = normalize_alias(alias)

    if not normalized_alias:
        return None

    return (
        User.objects.filter(
            user_type=UserType.CHILD,
            is_active=True,
            alias=normalized_alias,
        )
        .first()
    )


def get_child_from_discovery_token(
    *,
    token_hash: str,
) -> User | None:
    """
    Resuelve un token de discovery todavía utilizable.

    El selector no consume ni modifica el token.
    """

    if not token_hash:
        return None

    token = (
        ContactDiscoveryToken.objects.select_related("child")
        .filter(
            token_hash=token_hash,
            status=DiscoveryTokenStatus.ISSUED,
            expires_at__gt=timezone.now(),
            child__user_type=UserType.CHILD,
            child__is_active=True,
        )
        .first()
    )

    if token is None:
        return None

    return token.child


def list_sent_contact_requests(
    *,
    child: User,
) -> QuerySet[ContactRequest]:
    """
    Lista las solicitudes iniciadas por un CHILD activo.
    """

    if not _is_active_child(child):
        return ContactRequest.objects.none()

    return (
        ContactRequest.objects.filter(
            requester=child,
        )
        .select_related(
            "pair",
            "requester",
            "target",
            "discovery_token",
            "resolved_by",
        )
        .order_by("-created_at")
    )


def list_received_contact_requests(
    *,
    child: User,
) -> QuerySet[ContactRequest]:
    """
    Lista las solicitudes recibidas por un CHILD activo.
    """

    if not _is_active_child(child):
        return ContactRequest.objects.none()

    return (
        ContactRequest.objects.filter(
            target=child,
        )
        .select_related(
            "pair",
            "requester",
            "target",
            "discovery_token",
            "resolved_by",
        )
        .order_by("-created_at")
    )


def list_contacts_for_child(
    *,
    child: User,
) -> QuerySet[ContactRelationship]:
    """
    Lista las relaciones de contacto ACTIVE de un CHILD.

    Un bloqueo ACTIVE no elimina la relación de contacto. La decisión
    sobre si la comunicación está permitida pertenece a
    can_communicate().
    """

    if not _is_active_child(child):
        return ContactRelationship.objects.none()

    return (
        ContactRelationship.objects.filter(
            Q(pair__child_a=child)
            | Q(pair__child_b=child),
            status=ContactRelationshipStatus.ACTIVE,
        )
        .select_related(
            "pair",
            "pair__child_a",
            "pair__child_b",
            "source_request",
        )
        .order_by("-created_at")
    )


def list_blocks_for_child(
    *,
    child: User,
) -> QuerySet[ContactBlock]:
    """
    Lista el historial de bloqueos iniciados por un CHILD activo.

    No expone bloqueos donde el CHILD es únicamente la parte bloqueada.
    """

    if not _is_active_child(child):
        return ContactBlock.objects.none()

    return (
        ContactBlock.objects.filter(
            blocker=child,
        )
        .select_related(
            "pair",
            "blocker",
            "blocked",
            "origin_relationship",
            "resolved_by",
        )
        .order_by("-created_at")
    )


def _get_supervised_child_ids_for_guardian(
    *,
    guardian: User,
    primary_only: bool,
):
    """
    Devuelve IDs de CHILD bajo supervisión válida del guardian.

    La Membership del guardian y del CHILD deben pertenecer a la
    misma Family representada por la GuardianRelationship.
    """

    if (
        guardian.user_type != UserType.ADULT
        or not guardian.is_active
    ):
        return (
            GuardianRelationship.objects.none()
            .values_list("child_id", flat=True)
        )

    guardian_membership = FamilyMembership.objects.filter(
        family_id=OuterRef("family_id"),
        user_id=guardian.id,
        status=MembershipStatus.ACTIVE,
    )

    child_membership = FamilyMembership.objects.filter(
        family_id=OuterRef("family_id"),
        user_id=OuterRef("child_id"),
        status=MembershipStatus.ACTIVE,
    )

    relationships = (
        GuardianRelationship.objects.filter(
            guardian=guardian,
            status=GuardianRelationshipStatus.ACTIVE,
            family__status=FamilyStatus.ACTIVE,
            child__user_type=UserType.CHILD,
        )
        .annotate(
            guardian_membership_active=Exists(
                guardian_membership
            ),
            child_membership_active=Exists(
                child_membership
            ),
        )
        .filter(
            guardian_membership_active=True,
            child_membership_active=True,
        )
    )

    if primary_only:
        relationships = relationships.filter(
            role=GuardianRole.PRIMARY,
        )

    return (
        relationships
        .values_list("child_id", flat=True)
        .distinct()
    )


def list_pending_contact_approvals_for_guardian(
    *,
    guardian: User,
) -> QuerySet[ContactApproval]:
    """
    Lista approvals pendientes sobre las que el guardian mantiene
    actualmente autoridad PRIMARY válida.

    Una approval solo es accionable mientras su ContactRequest
    también permanece PENDING.
    """

    child_ids = _get_supervised_child_ids_for_guardian(
        guardian=guardian,
        primary_only=True,
    )

    return (
        ContactApproval.objects.filter(
            child_id__in=child_ids,
            decision=ContactApprovalDecision.PENDING,
            contact_request__status=ContactRequestStatus.PENDING,
        )
        .select_related(
            "contact_request",
            "contact_request__pair",
            "contact_request__requester",
            "contact_request__target",
            "child",
        )
        .order_by("created_at")
    )


def _can_guardian_supervise_child(
    *,
    guardian: User,
    child: User,
) -> bool:
    """
    Indica si el guardian mantiene actualmente alcance de supervisión
    válido sobre el CHILD.

    PRIMARY y SECONDARY poseen lectura. La capacidad de mutar
    recursos se controla en services.
    """

    if child.user_type != UserType.CHILD:
        return False

    return (
        _get_supervised_child_ids_for_guardian(
            guardian=guardian,
            primary_only=False,
        )
        .filter(child_id=child.id)
        .exists()
    )


def list_contact_requests_for_guardian(
    *,
    guardian: User,
    child: User,
) -> QuerySet[ContactRequest]:
    """
    Lista el historial de solicitudes de contacto donde participa
    un CHILD bajo supervisión válida del guardian.
    """

    if not _can_guardian_supervise_child(
        guardian=guardian,
        child=child,
    ):
        return ContactRequest.objects.none()

    return (
        ContactRequest.objects.filter(
            Q(requester=child)
            | Q(target=child)
        )
        .select_related(
            "pair",
            "requester",
            "target",
            "discovery_token",
            "resolved_by",
        )
        .order_by("-created_at")
    )


def list_contact_relationships_for_guardian(
    *,
    guardian: User,
    child: User,
) -> QuerySet[ContactRelationship]:
    """
    Lista el historial de relaciones de contacto del CHILD.

    Incluye ACTIVE y REVOKED porque la supervisión parental debe
    conservar visibilidad sobre el historial.
    """

    if not _can_guardian_supervise_child(
        guardian=guardian,
        child=child,
    ):
        return ContactRelationship.objects.none()

    return (
        ContactRelationship.objects.filter(
            Q(pair__child_a=child)
            | Q(pair__child_b=child)
        )
        .select_related(
            "pair",
            "pair__child_a",
            "pair__child_b",
            "source_request",
            "revoked_by",
        )
        .order_by("-created_at")
    )


def list_contact_blocks_for_guardian(
    *,
    guardian: User,
    child: User,
) -> QuerySet[ContactBlock]:
    """
    Lista bloqueos iniciados por el CHILD supervisado.

    No devuelve bloqueos donde el CHILD es únicamente la parte
    bloqueada, evitando exponer el motivo registrado por la otra
    familia.
    """

    if not _can_guardian_supervise_child(
        guardian=guardian,
        child=child,
    ):
        return ContactBlock.objects.none()

    return (
        ContactBlock.objects.filter(
            blocker=child,
        )
        .select_related(
            "pair",
            "blocker",
            "blocked",
            "origin_relationship",
            "resolved_by",
        )
        .order_by("-created_at")
    )

def get_contact_approval_for_guardian(
    *,
    guardian: User,
    approval_id,
) -> ContactApproval | None:
    """
    Obtiene una aprobación dentro del alcance familiar vigente
    del adulto, sin exigir autoridad PRIMARY.

    Este selector determina visibilidad, no autorización para decidir.
    """

    if (
        not isinstance(guardian, User)
        or guardian.pk is None
    ):
        return None

    try:
        approval_uuid = UUID(str(approval_id))
    except (TypeError, ValueError, AttributeError):
        return None

    child_ids = _get_supervised_child_ids_for_guardian(
        guardian=guardian,
        primary_only=False,
    )

    return (
        ContactApproval.objects.filter(
            pk=approval_uuid,
            child_id__in=child_ids,
        )
        .select_related(
            "child",
            "contact_request",
            "contact_request__requester",
            "contact_request__target",
        )
        .first()
    )

def get_child_for_guardian_supervision(
    *,
    guardian: User,
    child_id,
) -> User | None:
    """
    Resuelve un CHILD únicamente si pertenece al alcance
    actual de supervisión del adulto.

    No exige que el CHILD esté activo: la supervisión
    conserva acceso al historial mientras la relación
    familiar vigente autorice esa visibilidad.
    """

    if (
        not isinstance(guardian, User)
        or guardian.pk is None
    ):
        return None

    try:
        child_uuid = UUID(str(child_id))
    except (TypeError, ValueError, AttributeError):
        return None

    child = (
        User.objects.filter(
            pk=child_uuid,
            user_type=UserType.CHILD,
        )
        .first()
    )

    if child is None:
        return None

    if not _can_guardian_supervise_child(
        guardian=guardian,
        child=child,
    ):
        return None

    return child