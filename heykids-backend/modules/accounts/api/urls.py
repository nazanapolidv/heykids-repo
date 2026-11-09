from django.urls import path

from .views import (
    AdultMobileLoginView,
    AdultRegisterView,
    AdultWebLoginView,
    ChildChangePinView,
    ChildMobileLoginView,
    ChildWebLoginView,
    SessionMobileLogoutView,
    SessionMobileRefreshView,
    SessionWebLogoutView,
    SessionCurrentUserView,
    SessionWebRefreshView,
    csrf_token_view,
)

app_name = "accounts"


urlpatterns = [
    path(
        "me/",
        SessionCurrentUserView.as_view(),
        name="session-me",
    ),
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
    path(
        "session/csrf/",
        csrf_token_view,
        name="session-csrf",
    ),
    path(
        "session/refresh/web/",
        SessionWebRefreshView.as_view(),
        name="session-web-refresh",
    ),
    path(
        "session/refresh/mobile/",
        SessionMobileRefreshView.as_view(),
        name="session-mobile-refresh",
    ),
    path(
        "session/logout/web/",
        SessionWebLogoutView.as_view(),
        name="session-web-logout",
    ),
    path(
        "session/logout/mobile/",
        SessionMobileLogoutView.as_view(),
        name="session-mobile-logout",
    ),
    path(
        "children/login/web/",
        ChildWebLoginView.as_view(),
        name="child-web-login",
    ),
    path(
        "children/login/mobile/",
        ChildMobileLoginView.as_view(),
        name="child-mobile-login",
    ),
    path(
        "children/change-pin/",
        ChildChangePinView.as_view(),
        name="child-change-pin",
    ),
]
