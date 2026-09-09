from django.urls import path

from .views import (
    DiscoveryAliasView,
    DiscoveryQRResolveView,
    DiscoveryQRView,
)


app_name = "contacts"


urlpatterns = [
    path(
        "discovery/qr/",
        DiscoveryQRView.as_view(),
        name="discovery-qr",
    ),
    path(
        "discovery/alias/",
        DiscoveryAliasView.as_view(),
        name="discovery-alias",
    ),
    path(
        "discovery/qr/resolve/",
        DiscoveryQRResolveView.as_view(),
        name="discovery-qr-resolve",
    ),
]
