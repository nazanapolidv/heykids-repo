"""
Routing WebSocket de Messaging.
"""

from django.urls import path

from modules.messaging.consumers import (
    MessagingConsumer,
)


websocket_urlpatterns = [
    path(
        "ws/v1/messaging/",
        MessagingConsumer.as_asgi(),
        name="messaging-websocket",
    ),
]
