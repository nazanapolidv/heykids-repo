from django.urls import path

from .adult_ws_views import AdultWSTicketView
from .adult_counterpart_views import AdultCounterpartListView
from .adult_conversation_list_views import AdultConversationListView

from .adult_views import (
    AdultConversationResolveView,
    AdultConversationMessagesView,
)

from .views import (
    ConversationDetailView,
    ConversationListView,
    ConversationMessagesView,
    ConversationResolveView,
    WSTicketView,
)

from .supervision_views import (
    SupervisedConversationListView,
    SupervisedConversationDetailView,
    SupervisedConversationMessagesView,
)

app_name = "messaging"


urlpatterns = [
    path(
        "adult-ws-ticket/",
        AdultWSTicketView.as_view(),
        name="adult-ws-ticket",
    ),
    path(
        "adult-counterparts/",
        AdultCounterpartListView.as_view(),
        name="adult-counterpart-list",
    ),
    path(
        "adult-conversations/",
        AdultConversationListView.as_view(),
        name="adult-conversation-list",
    ),
    path(
        "adult-conversations/resolve/",
        AdultConversationResolveView.as_view(),
        name="adult-conversation-resolve",
    ),
    path(
        "adult-conversations/<uuid:conversation_id>/messages/",
        AdultConversationMessagesView.as_view(),
        name="adult-conversation-messages",
    ),
    path(
        "ws-ticket/",
        WSTicketView.as_view(),
        name="ws-ticket",
    ),
    path(
        "conversations/resolve/",
        ConversationResolveView.as_view(),
        name="conversation-resolve",
    ),
    path(
        "conversations/",
        ConversationListView.as_view(),
        name="conversation-list",
    ),
    path(
        "conversations/<uuid:conversation_id>/",
        ConversationDetailView.as_view(),
        name="conversation-detail",
    ),
    path(
        "conversations/<uuid:conversation_id>/messages/",
        ConversationMessagesView.as_view(),
        name="conversation-messages",
    ),
    path(
        "supervision/children/<uuid:child_id>/conversations/",
        SupervisedConversationListView.as_view(),
        name="supervision-conversation-list",
    ),

    path(
        "supervision/children/<uuid:child_id>/conversations/<uuid:conversation_id>/",
        SupervisedConversationDetailView.as_view(),
        name="supervision-conversation-detail",
    ),

    path(
        "supervision/children/<uuid:child_id>/conversations/<uuid:conversation_id>/messages/",
        SupervisedConversationMessagesView.as_view(),
        name="supervision-conversation-messages",
    ),
]
