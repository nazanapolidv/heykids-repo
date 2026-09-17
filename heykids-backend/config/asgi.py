"""
ASGI root de HeyKids.

HTTP continúa siendo atendido por Django.
WebSocket se enruta mediante Channels.

La autenticación WebSocket de Messaging no utiliza
AuthMiddlewareStack: M4 define un ticket one-shot propio.
"""

import os

from django.core.asgi import get_asgi_application


os.environ.setdefault(
    "DJANGO_SETTINGS_MODULE",
    "config.settings",
)

# Inicializar Django antes de importar routing que en el futuro
# pueda depender del app registry o modelos.
django_asgi_application = get_asgi_application()

from channels.routing import (  # noqa: E402
    ProtocolTypeRouter,
    URLRouter,
)

from modules.messaging.routing import (  # noqa: E402
    websocket_urlpatterns,
)


application = ProtocolTypeRouter({
    "http": django_asgi_application,
    "websocket": URLRouter(
        websocket_urlpatterns
    ),
})
