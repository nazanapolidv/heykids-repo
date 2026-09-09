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
]
