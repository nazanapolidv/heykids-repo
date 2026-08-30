from django.urls import path

from .views import (
    AdultMobileLoginView,
    AdultRegisterView,
    AdultWebLoginView,
)


app_name = "accounts"


urlpatterns = [
    path(
        "adults/register/",
        AdultRegisterView.as_view(),
        name="adult-register",
    ),
    path(
        "adults/login/web/",
        AdultWebLoginView.as_view(),
        name="adult-web-login",
    ),
    path(
    "adults/login/mobile/",
    AdultMobileLoginView.as_view(),
    name="adult-mobile-login",
    ),
]
