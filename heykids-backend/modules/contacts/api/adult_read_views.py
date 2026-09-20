"""M4.5.18D: consultas administrativas de solo lectura, habilitadas por flag.

Los datos de terceros solo se serializan tras resolver el alcance del usuario
actual dentro de la compuerta compartida de autorización. No incluye el
historial cifrado de Messaging ni permisos de supervisión transversal.
"""

from django.db.models import F
from rest_framework.exceptions import NotFound
from rest_framework.pagination import PageNumberPagination
from rest_framework.response import Response

from modules.common.locking import authorization_transaction
from modules.contacts.adult_add_services import _current_family_scope
from modules.contacts.adult_models import (
    AdultContactRelationship,
    AdultContactRequest,
    AdultContactRequestOperation,
    AdultContactRequestStatus,
    AdultInvitationDecision,
)
from modules.contacts.api.adult_admin_views import AdultAdminBase
from modules.families.models import (
    FamilyMembership,
    FamilyStatus,
    MembershipStatus,
)


class AdminReadPagination(PageNumberPagination):
    page_size = 50
    max_page_size = 50


def _current_family_id(*, actor_id, child_id):
    """Niega lecturas ambiguas y tutelas que ya no estén vigentes."""
    active_ids = list(
        FamilyMembership.objects.filter(
            user_id=child_id,
            status=MembershipStatus.ACTIVE,
            family__status=FamilyStatus.ACTIVE,
        ).values_list("family_id", flat=True).distinct()[:2]
    )
    if len(active_ids) != 1 or not _current_family_scope(
        actor_id=actor_id, child_id=child_id, family_id=active_ids[0],
    ):
        raise NotFound()
    return active_ids[0]


def _guardian_request_payload(obj):
    return {
        "id": str(obj.pk),
        "family_id": str(obj.family_id),
        "child_id": str(obj.child_id),
        "adult_id": str(obj.adult_id),
        "adult_alias": obj.adult.alias,
        "relationship_id": str(obj.relationship_id) if obj.relationship_id else None,
        "operation": obj.operation,
        "status": obj.status,
        "adult_decision": obj.adult_decision,
        "created_at": obj.created_at.isoformat(),
        "resolved_at": obj.resolved_at.isoformat() if obj.resolved_at else None,
    }


def _invitation_payload(obj):
    # La invitación no revela otros tutores, aprobaciones ni datos familiares.
    return {
        "id": str(obj.pk),
        "child_id": str(obj.child_id),
        "child_alias": obj.child.alias,
        "status": obj.status,
        "adult_decision": obj.adult_decision,
        "created_at": obj.created_at.isoformat(),
    }


def _relationship_payload(obj):
    return {
        "id": str(obj.pk),
        "child_id": str(obj.child_id),
        "adult_id": str(obj.adult_id),
        "adult_alias": obj.adult.alias,
        "source_request_id": str(obj.source_request_id),
        "status": obj.status,
        "created_at": obj.created_at.isoformat(),
        "revoked_at": obj.revoked_at.isoformat() if obj.revoked_at else None,
    }


class AdultGuardianRequestsView(AdultAdminBase):
    contact_rate_scope = "read"

    def get(self, request, child_id):
        with authorization_transaction():
            family_id = _current_family_id(
                actor_id=request.user.pk, child_id=child_id,
            )
            queryset = AdultContactRequest.objects.filter(
                child_id=child_id, family_id=family_id,
            ).select_related("adult").order_by("-created_at", "-id")
            paginator = AdminReadPagination()
            page = paginator.paginate_queryset(queryset, request, view=self)
            items = [_guardian_request_payload(obj) for obj in page]
            return paginator.get_paginated_response(items)


class AdultGuardianRelationshipsView(AdultAdminBase):
    contact_rate_scope = "read"

    def get(self, request, child_id):
        with authorization_transaction():
            family_id = _current_family_id(
                actor_id=request.user.pk, child_id=child_id,
            )
            queryset = AdultContactRelationship.objects.filter(
                child_id=child_id, source_request__family_id=family_id,
            ).select_related("adult").order_by("-created_at", "-id")
            paginator = AdminReadPagination()
            page = paginator.paginate_queryset(queryset, request, view=self)
            items = [_relationship_payload(obj) for obj in page]
            return paginator.get_paginated_response(items)


class AdultPendingInvitationsView(AdultAdminBase):
    contact_rate_scope = "read"

    def get(self, request):
        with authorization_transaction():
            queryset = AdultContactRequest.objects.filter(
                adult_id=request.user.pk,
                operation=AdultContactRequestOperation.ADD,
                status=AdultContactRequestStatus.PENDING,
                adult_decision=AdultInvitationDecision.PENDING,
                family__status=FamilyStatus.ACTIVE,
                child__is_active=True,
                child__family_memberships__family_id=F("family_id"),
                child__family_memberships__status=MembershipStatus.ACTIVE,
            ).select_related("child").order_by("-created_at", "-id")
            paginator = AdminReadPagination()
            page = paginator.paginate_queryset(queryset, request, view=self)
            items = [_invitation_payload(obj) for obj in page]
            return paginator.get_paginated_response(items)


class AdultAdministrativeRequestDetailView(AdultAdminBase):
    contact_rate_scope = "read"

    def get(self, request, request_id):
        with authorization_transaction():
            obj = AdultContactRequest.objects.select_related(
                "adult", "child",
            ).filter(pk=request_id).first()
            if obj is None:
                raise NotFound()
            # La identidad invitada solamente puede consultar su propio ADD.
            if (obj.operation == AdultContactRequestOperation.ADD
                    and obj.adult_id == request.user.pk):
                return Response(_invitation_payload(obj))
            # Los tutores actuales solo ven procedimientos de la familia vigente.
            family_id = _current_family_id(
                actor_id=request.user.pk, child_id=obj.child_id,
            )
            if obj.family_id != family_id:
                raise NotFound()
            return Response(_guardian_request_payload(obj))
