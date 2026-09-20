from django.urls import path

from .adult_ws_views import AdultWSTicketView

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


app_name = "messaging"


urlpatterns = [
    path(
        "adult-ws-ticket/",
        AdultWSTicketView.as_view(),
        name="adult-ws-ticket",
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
]
