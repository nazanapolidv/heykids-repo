from django.urls import path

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
