from django.contrib import admin
from django.urls import include, path

from core.health import health_check


urlpatterns = [
    path(
        "api/v1/alerts/",
        include("modules.alerts.api.urls"),
    ),

    path("admin/", admin.site.urls),
    path("health/", health_check, name="health"),
    path(
        "api/v1/accounts/",
        include("modules.accounts.api.urls"),
    ),
    path(
        "api/v1/families/",
        include("modules.families.api.urls"),
    ),
    path(
    "api/v1/contacts/",
    include("modules.contacts.api.urls"),
),    path(
        "api/v1/messaging/",
        include("modules.messaging.api.urls"),
    ),

]