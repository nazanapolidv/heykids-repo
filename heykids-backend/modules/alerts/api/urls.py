"""Rutas HTTP de M7.3."""

from django.urls import path

from .views import (
    AlertDetailView,
    AlertListView,
    AlertMarkReadView,
)

app_name = "alerts"

urlpatterns = [
    path("", AlertListView.as_view(), name="alert-list"),
    path(
        "<uuid:alert_id>/",
        AlertDetailView.as_view(),
        name="alert-detail",
    ),
    path(
        "<uuid:alert_id>/read/",
        AlertMarkReadView.as_view(),
        name="alert-read",
    ),
]
