from django.urls import path

from .views import (
    ContactRequestByAliasView,
    ContactRequestByQRView,
    ContactRequestCancelView,
    ContactRequestsReceivedView,
    ContactRequestsSentView,
    DiscoveryAliasView,
    DiscoveryQRResolveView,
    DiscoveryQRView,
    ContactApprovalApproveView,
    ContactApprovalRejectView,
    ContactApprovalsPendingView,
    ContactListView,
    ContactRelationshipBlockView,
    GuardianChildBlocksView,
    GuardianChildRelationshipsView,
    GuardianChildRequestsView,
    ContactBlockResolveView,
    ContactRelationshipRevokeView,
)


app_name = "contacts"


urlpatterns = [
    path(
        "discovery/alias/",
        DiscoveryAliasView.as_view(),
        name="discovery-alias",
    ),
    path(
        "discovery/qr/",
        DiscoveryQRView.as_view(),
        name="discovery-qr",
    ),
    path(
        "discovery/qr/resolve/",
        DiscoveryQRResolveView.as_view(),
        name="discovery-qr-resolve",
    ),
    path(
        "requests/by-alias/",
        ContactRequestByAliasView.as_view(),
        name="request-by-alias",
    ),
    path(
        "requests/by-qr/",
        ContactRequestByQRView.as_view(),
        name="request-by-qr",
    ),
    path(
        "requests/sent/",
        ContactRequestsSentView.as_view(),
        name="requests-sent",
    ),
    path(
        "requests/received/",
        ContactRequestsReceivedView.as_view(),
        name="requests-received",
    ),
    path(
        "requests/<uuid:request_id>/cancel/",
        ContactRequestCancelView.as_view(),
        name="request-cancel",
    ),
    path(
        "approvals/pending/",
        ContactApprovalsPendingView.as_view(),
        name="approvals-pending",
    ),
    path(
        "approvals/<uuid:approval_id>/approve/",
        ContactApprovalApproveView.as_view(),
        name="approval-approve",
    ),
    path(
        "approvals/<uuid:approval_id>/reject/",
        ContactApprovalRejectView.as_view(),
        name="approval-reject",
    ),
    path(
        "",
        ContactListView.as_view(),
        name="contact-list",
    ),
    path(
        "relationships/<uuid:relationship_id>/block/",
        ContactRelationshipBlockView.as_view(),
        name="relationship-block",
    ),
    path(
        "children/<uuid:child_id>/requests/",
        GuardianChildRequestsView.as_view(),
        name="child-requests",
    ),
    path(
        "children/<uuid:child_id>/relationships/",
        GuardianChildRelationshipsView.as_view(),
        name="child-relationships",
    ),
    path(
        "children/<uuid:child_id>/blocks/",
        GuardianChildBlocksView.as_view(),
        name="child-blocks",
    ),
    path(
        "blocks/<uuid:block_id>/resolve/",
        ContactBlockResolveView.as_view(),
        name="block-resolve",
    ),
    path(
        "relationships/<uuid:relationship_id>/revoke/",
        ContactRelationshipRevokeView.as_view(),
        name="relationship-revoke",
    ),
]

# M4.5.18A — Rutas administrativas ADD, feature flag deshabilitada por defecto.
from .adult_admin_views import (
    AdultAddCreateView,
    AdultAddGuardianDecisionView,
    AdultAddInvitationDecisionView,
)

urlpatterns += [
    path('adult/requests/', AdultAddCreateView.as_view(), name='adult-add-create'),
    path('adult/requests/<uuid:request_id>/guardian-decision/',
         AdultAddGuardianDecisionView.as_view(), name='adult-add-guardian-decision'),
    path('adult/requests/<uuid:request_id>/invitation-decision/',
         AdultAddInvitationDecisionView.as_view(), name='adult-add-invitation-decision'),
]

# M4.5.18B — Intervenciones administrativas. Feature flag de ADD compartida.
from .adult_intervention_views import (
    AdultContactInterventionCreateView,
    AdultContactInterventionDecisionView,
)

urlpatterns += [
    path(
        "adult/relationships/<uuid:relationship_id>/<str:action>/",
        AdultContactInterventionCreateView.as_view(),
        name="adult-intervention-create",
    ),
    path(
        "adult/requests/<uuid:request_id>/intervention-decision/",
        AdultContactInterventionDecisionView.as_view(),
        name="adult-intervention-decision",
    ),
]
