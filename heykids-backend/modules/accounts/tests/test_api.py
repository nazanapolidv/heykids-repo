from datetime import date

from django.urls import reverse
from django.conf import settings

from rest_framework import status
from rest_framework.test import APIClient, APITestCase
from rest_framework_simplejwt.tokens import AccessToken, RefreshToken
from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken

from modules.accounts.models import User, UserType
from modules.accounts.services import (
    register_adult,
    register_child,
)
from modules.accounts.tokens import issue_auth_tokens

class AdultMobileLoginAPITests(APITestCase):
    EMAIL = "adult.mobile@example.com"
    PASSWORD = "StrongPass-8472!x"

    def setUp(self):
        self.url = reverse("accounts:adult-mobile-login")

        self.adult = register_adult(
            email=self.EMAIL,
            alias="adult.mobile",
            password=self.PASSWORD,
        )

    def test_valid_login_returns_access_refresh_and_user(self):
        response = self.client.post(
            self.url,
            {
                "email": self.EMAIL,
                "password": self.PASSWORD,
            },
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_200_OK,
        )

        self.assertIn("access", response.data)
        self.assertIn("refresh", response.data)
        self.assertIn("user", response.data)

        self.assertEqual(
            response.data["user"]["id"],
            str(self.adult.id),
        )
        self.assertEqual(
            response.data["user"]["alias"],
            "adult.mobile",
        )
        self.assertEqual(
            response.data["user"]["user_type"],
            UserType.ADULT,
        )

    def test_access_and_refresh_tokens_identify_same_adult(self):
        response = self.client.post(
            self.url,
            {
                "email": self.EMAIL,
                "password": self.PASSWORD,
            },
            format="json",
        )

        access = AccessToken(
            response.data["access"]
        )

        refresh = RefreshToken(
            response.data["refresh"]
        )

        self.assertEqual(
            str(access["user_id"]),
            str(self.adult.id),
        )
        self.assertEqual(
            access["user_type"],
            UserType.ADULT,
        )

        self.assertEqual(
            str(refresh["user_id"]),
            str(self.adult.id),
        )
        self.assertEqual(
            refresh["user_type"],
            UserType.ADULT,
        )

    def test_mobile_login_does_not_set_refresh_cookie(self):
        response = self.client.post(
            self.url,
            {
                "email": self.EMAIL,
                "password": self.PASSWORD,
            },
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_200_OK,
        )

        self.assertNotIn(
            settings.AUTH_REFRESH_COOKIE_NAME,
            response.cookies,
        )

    def test_password_is_not_returned(self):
        response = self.client.post(
            self.url,
            {
                "email": self.EMAIL,
                "password": self.PASSWORD,
            },
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_200_OK,
        )

        self.assertNotIn(
            "password",
            response.data,
        )
        self.assertNotIn(
            "password",
            response.data["user"],
        )

    def test_invalid_credentials_return_generic_400(self):
        response = self.client.post(
            self.url,
            {
                "email": self.EMAIL,
                "password": "WrongPassword-9281!",
            },
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_400_BAD_REQUEST,
        )

        self.assertIn(
            "non_field_errors",
            response.data,
        )

        self.assertNotIn(
            "access",
            response.data,
        )
        self.assertNotIn(
            "refresh",
            response.data,
        )

    def test_inactive_adult_cannot_login(self):
        self.adult.is_active = False
        self.adult.save(
            update_fields=[
                "is_active",
                "updated_at",
            ]
        )

        response = self.client.post(
            self.url,
            {
                "email": self.EMAIL,
                "password": self.PASSWORD,
            },
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_400_BAD_REQUEST,
        )

        self.assertNotIn(
            "access",
            response.data,
        )
        self.assertNotIn(
            "refresh",
            response.data,
        )

class AdultWebLoginAPITests(APITestCase):
    EMAIL = "adult.web@example.com"
    PASSWORD = "StrongPass-8472!x"

    def setUp(self):
        self.url = reverse("accounts:adult-web-login")

        self.adult = register_adult(
            email=self.EMAIL,
            alias="adult.web",
            password=self.PASSWORD,
        )

    def test_valid_login_returns_access_and_user(self):
        response = self.client.post(
            self.url,
            {
                "email": self.EMAIL,
                "password": self.PASSWORD,
            },
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_200_OK,
        )

        self.assertIn("access", response.data)
        self.assertIn("user", response.data)

        self.assertEqual(
            response.data["user"]["id"],
            str(self.adult.id),
        )
        self.assertEqual(
            response.data["user"]["alias"],
            "adult.web",
        )
        self.assertEqual(
            response.data["user"]["user_type"],
            UserType.ADULT,
        )

    def test_web_login_never_returns_refresh_in_body(self):
        response = self.client.post(
            self.url,
            {
                "email": self.EMAIL,
                "password": self.PASSWORD,
            },
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_200_OK,
        )

        self.assertNotIn(
            "refresh",
            response.data,
        )

    def test_web_login_sets_httponly_refresh_cookie(self):
        response = self.client.post(
            self.url,
            {
                "email": self.EMAIL,
                "password": self.PASSWORD,
            },
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_200_OK,
        )

        cookie = response.cookies[
            settings.AUTH_REFRESH_COOKIE_NAME
        ]

        self.assertTrue(
            bool(cookie["httponly"])
        )
        self.assertEqual(
            bool(cookie["secure"]),
            settings.AUTH_REFRESH_COOKIE_SECURE,
        )
        self.assertEqual(
            cookie["samesite"],
            settings.AUTH_REFRESH_COOKIE_SAMESITE,
        )
        self.assertEqual(
            cookie["path"],
            settings.AUTH_REFRESH_COOKIE_PATH,
        )

    def test_access_and_refresh_tokens_identify_same_adult(self):
        response = self.client.post(
            self.url,
            {
                "email": self.EMAIL,
                "password": self.PASSWORD,
            },
            format="json",
        )

        access = AccessToken(
            response.data["access"]
        )

        refresh_cookie = response.cookies[
            settings.AUTH_REFRESH_COOKIE_NAME
        ]

        refresh = RefreshToken(
            refresh_cookie.value
        )

        self.assertEqual(
            str(access["user_id"]),
            str(self.adult.id),
        )
        self.assertEqual(
            access["user_type"],
            UserType.ADULT,
        )

        self.assertEqual(
            str(refresh["user_id"]),
            str(self.adult.id),
        )
        self.assertEqual(
            refresh["user_type"],
            UserType.ADULT,
        )

    def test_invalid_credentials_return_generic_400_without_cookie(self):
        response = self.client.post(
            self.url,
            {
                "email": self.EMAIL,
                "password": "WrongPassword-9281!",
            },
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_400_BAD_REQUEST,
        )

        self.assertIn(
            "non_field_errors",
            response.data,
        )

        self.assertNotIn(
            settings.AUTH_REFRESH_COOKIE_NAME,
            response.cookies,
        )

    def test_inactive_adult_cannot_login(self):
        self.adult.is_active = False
        self.adult.save(
            update_fields=[
                "is_active",
                "updated_at",
            ]
        )

        response = self.client.post(
            self.url,
            {
                "email": self.EMAIL,
                "password": self.PASSWORD,
            },
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_400_BAD_REQUEST,
        )

        self.assertNotIn(
            settings.AUTH_REFRESH_COOKIE_NAME,
            response.cookies,
        )

class AdultRegisterAPITests(APITestCase):
    PASSWORD = "StrongPass-8472!x"

    def setUp(self):
        self.url = reverse("accounts:adult-register")

    def test_register_adult_returns_201(self):
        response = self.client.post(
            self.url,
            {
                "email": "  ADULT.HTTP@EXAMPLE.COM  ",
                "alias": "  Adult.Http  ",
                "password": self.PASSWORD,
            },
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_201_CREATED,
        )

        self.assertEqual(
            response.data["email"],
            "adult.http@example.com",
        )
        self.assertEqual(
            response.data["alias"],
            "adult.http",
        )
        self.assertEqual(
            response.data["user_type"],
            UserType.ADULT,
        )

        self.assertTrue(
            User.objects.filter(
                email="adult.http@example.com"
            ).exists()
        )

    def test_register_endpoint_does_not_require_authentication(self):
        response = self.client.post(
            self.url,
            {
                "email": "public.register@example.com",
                "alias": "public.register",
                "password": self.PASSWORD,
            },
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_201_CREATED,
        )

    def test_password_is_not_returned(self):
        response = self.client.post(
            self.url,
            {
                "email": "private.http@example.com",
                "alias": "private.http",
                "password": self.PASSWORD,
            },
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_201_CREATED,
        )
        self.assertNotIn(
            "password",
            response.data,
        )

    def test_invalid_payload_returns_400(self):
        response = self.client.post(
            self.url,
            {
                "email": "not-an-email",
                "alias": "ab",
            },
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_400_BAD_REQUEST,
        )

        self.assertIn("email", response.data)
        self.assertIn("alias", response.data)
        self.assertIn("password", response.data)

    def test_weak_password_returns_400_and_does_not_create_user(self):
        response = self.client.post(
            self.url,
            {
                "email": "weak.http@example.com",
                "alias": "weak.http",
                "password": "123456",
            },
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_400_BAD_REQUEST,
        )

        self.assertFalse(
            User.objects.filter(
                email="weak.http@example.com"
            ).exists()
        )

    def test_cp03_http_password_policy_returns_field_errors(self):
        """CP-03: la API aplica la política y localiza los errores."""
        cases = (
            (
                "no_uppercase",
                "clavefuerte2026!",
                "mayúscula",
            ),
            (
                "no_digit",
                "ClaveMuySegura!",
                "número",
            ),
            (
                "too_short",
                "Abc123",
                "demasiado corta",
            ),
            (
                "common",
                "password",
                "demasiado común",
            ),
        )

        for label, password, expected_message in cases:
            with self.subTest(case=label):
                email = f"cp03.http.{label}@example.com"
                alias = f"cp03.http.{label}"

                response = self.client.post(
                    self.url,
                    {
                        "email": email,
                        "alias": alias,
                        "password": password,
                    },
                    format="json",
                )

                self.assertEqual(
                    response.status_code,
                    status.HTTP_400_BAD_REQUEST,
                )

                self.assertIn("password", response.data)
                self.assertNotIn(
                    "non_field_errors",
                    response.data,
                )

                messages = [
                    str(message).lower()
                    for message in response.data["password"]
                ]

                self.assertTrue(
                    any(
                        expected_message in message
                        for message in messages
                    ),
                    msg=f"{label}: {messages}",
                )

                self.assertFalse(
                    User.objects.filter(email=email).exists()
                )
                self.assertFalse(
                    User.objects.filter(alias=alias).exists()
                )

    def test_duplicate_email_returns_400(self):
        register_adult(
            email="duplicate.http@example.com",
            alias="duplicate.one",
            password=self.PASSWORD,
        )

        response = self.client.post(
            self.url,
            {
                "email": "DUPLICATE.HTTP@EXAMPLE.COM",
                "alias": "duplicate.two",
                "password": self.PASSWORD,
            },
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_400_BAD_REQUEST,
        )

        self.assertEqual(
            User.objects.filter(
                email="duplicate.http@example.com"
            ).count(),
            1,
        )

    def test_duplicate_alias_returns_400(self):
        register_adult(
            email="duplicate.one@example.com",
            alias="duplicate.http",
            password=self.PASSWORD,
        )

        response = self.client.post(
            self.url,
            {
                "email": "duplicate.two@example.com",
                "alias": "DUPLICATE.HTTP",
                "password": self.PASSWORD,
            },
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_400_BAD_REQUEST,
        )

        self.assertEqual(
            User.objects.filter(
                alias="duplicate.http"
            ).count(),
            1,
        )

class WebCSRFSecurityTests(APITestCase):
    EMAIL = "csrf.web@example.com"
    PASSWORD = "StrongPass-8472!x"

    def setUp(self):
        self.client = APIClient(
            enforce_csrf_checks=True
        )

        self.csrf_url = reverse(
            "accounts:session-csrf"
        )

        self.web_login_url = reverse(
            "accounts:adult-web-login"
        )

        self.mobile_login_url = reverse(
            "accounts:adult-mobile-login"
        )

        self.adult = register_adult(
            email=self.EMAIL,
            alias="csrf.web",
            password=self.PASSWORD,
        )

    def test_csrf_endpoint_returns_token_and_cookie(self):
        response = self.client.get(
            self.csrf_url
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_200_OK,
        )

        self.assertIn(
            "csrf_token",
            response.json(),
        )

        self.assertIn(
            "csrftoken",
            response.cookies,
        )

    def test_web_login_without_csrf_returns_403(self):
        response = self.client.post(
            self.web_login_url,
            {
                "email": self.EMAIL,
                "password": self.PASSWORD,
            },
            format="json",
            HTTP_ORIGIN="http://localhost:5173",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_403_FORBIDDEN,
        )

        self.assertNotIn(
            settings.AUTH_REFRESH_COOKIE_NAME,
            response.cookies,
        )

    def test_web_login_with_valid_csrf_succeeds(self):
        csrf_response = self.client.get(
            self.csrf_url
        )

        csrf_token = csrf_response.json()[
            "csrf_token"
        ]

        response = self.client.post(
            self.web_login_url,
            {
                "email": self.EMAIL,
                "password": self.PASSWORD,
            },
            format="json",
            HTTP_X_CSRFTOKEN=csrf_token,
            HTTP_ORIGIN="http://localhost:5173",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_200_OK,
        )

        self.assertIn(
            "access",
            response.data,
        )

        self.assertIn(
            settings.AUTH_REFRESH_COOKIE_NAME,
            response.cookies,
        )

    def test_mobile_login_does_not_require_csrf(self):
        response = self.client.post(
            self.mobile_login_url,
            {
                "email": self.EMAIL,
                "password": self.PASSWORD,
            },
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_200_OK,
        )

        self.assertIn(
            "access",
            response.data,
        )
        self.assertIn(
            "refresh",
            response.data,
        )

class SessionWebRefreshAPITests(APITestCase):
    EMAIL = "refresh.web@example.com"
    PASSWORD = "StrongPass-8472!x"

    def setUp(self):
        self.client = APIClient(
            enforce_csrf_checks=True
        )

        self.csrf_url = reverse(
            "accounts:session-csrf"
        )

        self.login_url = reverse(
            "accounts:adult-web-login"
        )

        self.refresh_url = reverse(
            "accounts:session-web-refresh"
        )

        self.adult = register_adult(
            email=self.EMAIL,
            alias="refresh.web",
            password=self.PASSWORD,
        )

    def _get_csrf_token(self):
        response = self.client.get(
            self.csrf_url
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_200_OK,
        )

        return response.json()["csrf_token"]

    def _login(self, csrf_token):
        response = self.client.post(
            self.login_url,
            {
                "email": self.EMAIL,
                "password": self.PASSWORD,
            },
            format="json",
            HTTP_X_CSRFTOKEN=csrf_token,
            HTTP_ORIGIN="http://localhost:5173",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_200_OK,
        )

        return response

    def test_refresh_without_csrf_returns_403(self):
        csrf_token = self._get_csrf_token()
        self._login(csrf_token)

        response = self.client.post(
            self.refresh_url,
            {},
            format="json",
            HTTP_ORIGIN="http://localhost:5173",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_403_FORBIDDEN,
        )

    def test_refresh_without_cookie_returns_401(self):
        csrf_token = self._get_csrf_token()

        response = self.client.post(
            self.refresh_url,
            {},
            format="json",
            HTTP_X_CSRFTOKEN=csrf_token,
            HTTP_ORIGIN="http://localhost:5173",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_401_UNAUTHORIZED,
        )

    def test_valid_refresh_returns_new_access(self):
        csrf_token = self._get_csrf_token()
        self._login(csrf_token)

        response = self.client.post(
            self.refresh_url,
            {},
            format="json",
            HTTP_X_CSRFTOKEN=csrf_token,
            HTTP_ORIGIN="http://localhost:5173",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_200_OK,
        )

        self.assertIn(
            "access",
            response.data,
        )

        access = AccessToken(
            response.data["access"]
        )

        self.assertEqual(
            str(access["user_id"]),
            str(self.adult.id),
        )

        self.assertEqual(
            access["user_type"],
            UserType.ADULT,
        )

    def test_refresh_is_never_returned_in_body(self):
        csrf_token = self._get_csrf_token()
        self._login(csrf_token)

        response = self.client.post(
            self.refresh_url,
            {},
            format="json",
            HTTP_X_CSRFTOKEN=csrf_token,
            HTTP_ORIGIN="http://localhost:5173",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_200_OK,
        )

        self.assertNotIn(
            "refresh",
            response.data,
        )

    def test_refresh_cookie_is_rotated(self):
        csrf_token = self._get_csrf_token()

        login_response = self._login(
            csrf_token
        )

        old_refresh = login_response.cookies[
            settings.AUTH_REFRESH_COOKIE_NAME
        ].value

        response = self.client.post(
            self.refresh_url,
            {},
            format="json",
            HTTP_X_CSRFTOKEN=csrf_token,
            HTTP_ORIGIN="http://localhost:5173",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_200_OK,
        )

        new_refresh = response.cookies[
            settings.AUTH_REFRESH_COOKIE_NAME
        ].value

        self.assertNotEqual(
            old_refresh,
            new_refresh,
        )

    def test_old_refresh_is_blacklisted_after_rotation(self):
        csrf_token = self._get_csrf_token()

        login_response = self._login(
            csrf_token
        )

        old_refresh = RefreshToken(
            login_response.cookies[
                settings.AUTH_REFRESH_COOKIE_NAME
            ].value
        )

        old_jti = old_refresh["jti"]

        response = self.client.post(
            self.refresh_url,
            {},
            format="json",
            HTTP_X_CSRFTOKEN=csrf_token,
            HTTP_ORIGIN="http://localhost:5173",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_200_OK,
        )

        self.assertTrue(
            BlacklistedToken.objects.filter(
                token__jti=old_jti
            ).exists()
        )

    def test_old_refresh_cannot_be_reused(self):
        csrf_token = self._get_csrf_token()

        login_response = self._login(
            csrf_token
        )

        old_refresh = login_response.cookies[
            settings.AUTH_REFRESH_COOKIE_NAME
        ].value

        first_refresh_response = self.client.post(
            self.refresh_url,
            {},
            format="json",
            HTTP_X_CSRFTOKEN=csrf_token,
            HTTP_ORIGIN="http://localhost:5173",
        )

        self.assertEqual(
            first_refresh_response.status_code,
            status.HTTP_200_OK,
        )

        self.client.cookies[
            settings.AUTH_REFRESH_COOKIE_NAME
        ] = old_refresh

        second_response = self.client.post(
            self.refresh_url,
            {},
            format="json",
            HTTP_X_CSRFTOKEN=csrf_token,
            HTTP_ORIGIN="http://localhost:5173",
        )

        self.assertEqual(
            second_response.status_code,
            status.HTTP_401_UNAUTHORIZED,
        )

class SessionMobileRefreshAPITests(APITestCase):
    EMAIL = "refresh.mobile@example.com"
    PASSWORD = "StrongPass-8472!x"

    def setUp(self):
        self.url = reverse(
            "accounts:session-mobile-refresh"
        )

        self.adult = register_adult(
            email=self.EMAIL,
            alias="refresh.mobile",
            password=self.PASSWORD,
        )

        self.tokens = issue_auth_tokens(
            user=self.adult
        )

    def test_valid_refresh_returns_new_access_and_refresh(self):
        response = self.client.post(
            self.url,
            {
                "refresh": self.tokens.refresh,
            },
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_200_OK,
        )

        self.assertIn("access", response.data)
        self.assertIn("refresh", response.data)

        access = AccessToken(
            response.data["access"]
        )

        refresh = RefreshToken(
            response.data["refresh"]
        )

        self.assertEqual(
            str(access["user_id"]),
            str(self.adult.id),
        )
        self.assertEqual(
            access["user_type"],
            UserType.ADULT,
        )

        self.assertEqual(
            str(refresh["user_id"]),
            str(self.adult.id),
        )
        self.assertEqual(
            refresh["user_type"],
            UserType.ADULT,
        )

    def test_refresh_token_is_rotated(self):
        response = self.client.post(
            self.url,
            {
                "refresh": self.tokens.refresh,
            },
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_200_OK,
        )

        self.assertNotEqual(
            response.data["refresh"],
            self.tokens.refresh,
        )

    def test_old_refresh_is_blacklisted_after_rotation(self):
        old_refresh = RefreshToken(
            self.tokens.refresh
        )

        old_jti = old_refresh["jti"]

        response = self.client.post(
            self.url,
            {
                "refresh": self.tokens.refresh,
            },
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_200_OK,
        )

        self.assertTrue(
            BlacklistedToken.objects.filter(
                token__jti=old_jti
            ).exists()
        )

    def test_old_refresh_cannot_be_reused(self):
        first_response = self.client.post(
            self.url,
            {
                "refresh": self.tokens.refresh,
            },
            format="json",
        )

        self.assertEqual(
            first_response.status_code,
            status.HTTP_200_OK,
        )

        second_response = self.client.post(
            self.url,
            {
                "refresh": self.tokens.refresh,
            },
            format="json",
        )

        self.assertEqual(
            second_response.status_code,
            status.HTTP_401_UNAUTHORIZED,
        )

    def test_invalid_refresh_returns_401(self):
        response = self.client.post(
            self.url,
            {
                "refresh": "this-is-not-a-valid-jwt",
            },
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_401_UNAUTHORIZED,
        )

    def test_missing_refresh_returns_400(self):
        response = self.client.post(
            self.url,
            {},
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_400_BAD_REQUEST,
        )

        self.assertIn(
            "refresh",
            response.data,
        )

    def test_mobile_refresh_does_not_use_cookie_or_require_csrf(self):
        csrf_client = APIClient(
            enforce_csrf_checks=True
        )

        response = csrf_client.post(
            self.url,
            {
                "refresh": self.tokens.refresh,
            },
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_200_OK,
        )

        self.assertNotIn(
            settings.AUTH_REFRESH_COOKIE_NAME,
            response.cookies,
        )

class SessionWebLogoutAPITests(APITestCase):
    EMAIL = "logout.web@example.com"
    PASSWORD = "StrongPass-8472!x"

    def setUp(self):
        self.client = APIClient(
            enforce_csrf_checks=True
        )

        self.csrf_url = reverse(
            "accounts:session-csrf"
        )

        self.login_url = reverse(
            "accounts:adult-web-login"
        )

        self.logout_url = reverse(
            "accounts:session-web-logout"
        )

        self.adult = register_adult(
            email=self.EMAIL,
            alias="logout.web",
            password=self.PASSWORD,
        )

    def _get_csrf_token(self):
        response = self.client.get(
            self.csrf_url
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_200_OK,
        )

        return response.json()["csrf_token"]

    def _login(self, csrf_token):
        response = self.client.post(
            self.login_url,
            {
                "email": self.EMAIL,
                "password": self.PASSWORD,
            },
            format="json",
            HTTP_X_CSRFTOKEN=csrf_token,
            HTTP_ORIGIN="http://localhost:5173",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_200_OK,
        )

        return response

    def test_valid_logout_returns_204(self):
        csrf_token = self._get_csrf_token()
        self._login(csrf_token)

        response = self.client.post(
            self.logout_url,
            {},
            format="json",
            HTTP_X_CSRFTOKEN=csrf_token,
            HTTP_ORIGIN="http://localhost:5173",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_204_NO_CONTENT,
        )

    def test_logout_blacklists_refresh_token(self):
        csrf_token = self._get_csrf_token()

        login_response = self._login(
            csrf_token
        )

        refresh = RefreshToken(
            login_response.cookies[
                settings.AUTH_REFRESH_COOKIE_NAME
            ].value
        )

        jti = refresh["jti"]

        self.assertFalse(
            BlacklistedToken.objects.filter(
                token__jti=jti
            ).exists()
        )

        response = self.client.post(
            self.logout_url,
            {},
            format="json",
            HTTP_X_CSRFTOKEN=csrf_token,
            HTTP_ORIGIN="http://localhost:5173",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_204_NO_CONTENT,
        )

        self.assertTrue(
            BlacklistedToken.objects.filter(
                token__jti=jti
            ).exists()
        )

    def test_logout_deletes_refresh_cookie(self):
        csrf_token = self._get_csrf_token()
        self._login(csrf_token)

        response = self.client.post(
            self.logout_url,
            {},
            format="json",
            HTTP_X_CSRFTOKEN=csrf_token,
            HTTP_ORIGIN="http://localhost:5173",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_204_NO_CONTENT,
        )

        cookie = response.cookies[
            settings.AUTH_REFRESH_COOKIE_NAME
        ]

        self.assertEqual(
            cookie.value,
            "",
        )

        self.assertEqual(
            int(cookie["max-age"]),
            0,
        )

        self.assertEqual(
            cookie["path"],
            settings.AUTH_REFRESH_COOKIE_PATH,
        )

    def test_logout_without_csrf_returns_403_and_does_not_blacklist(self):
        csrf_token = self._get_csrf_token()

        login_response = self._login(
            csrf_token
        )

        refresh = RefreshToken(
            login_response.cookies[
                settings.AUTH_REFRESH_COOKIE_NAME
            ].value
        )

        jti = refresh["jti"]

        response = self.client.post(
            self.logout_url,
            {},
            format="json",
            HTTP_ORIGIN="http://localhost:5173",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_403_FORBIDDEN,
        )

        self.assertFalse(
            BlacklistedToken.objects.filter(
                token__jti=jti
            ).exists()
        )

    def test_logout_without_refresh_cookie_is_idempotent(self):
        csrf_token = self._get_csrf_token()

        response = self.client.post(
            self.logout_url,
            {},
            format="json",
            HTTP_X_CSRFTOKEN=csrf_token,
            HTTP_ORIGIN="http://localhost:5173",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_204_NO_CONTENT,
        )

        self.assertIn(
            settings.AUTH_REFRESH_COOKIE_NAME,
            response.cookies,
        )

    def test_logout_with_already_blacklisted_refresh_is_idempotent(self):
        csrf_token = self._get_csrf_token()

        login_response = self._login(
            csrf_token
        )

        old_refresh = login_response.cookies[
            settings.AUTH_REFRESH_COOKIE_NAME
        ].value

        first_response = self.client.post(
            self.logout_url,
            {},
            format="json",
            HTTP_X_CSRFTOKEN=csrf_token,
            HTTP_ORIGIN="http://localhost:5173",
        )

        self.assertEqual(
            first_response.status_code,
            status.HTTP_204_NO_CONTENT,
        )

        # Simulamos que el navegador vuelve a enviar el
        # refresh anterior, que ya se encuentra blacklisted.
        self.client.cookies[
            settings.AUTH_REFRESH_COOKIE_NAME
        ] = old_refresh

        second_response = self.client.post(
            self.logout_url,
            {},
            format="json",
            HTTP_X_CSRFTOKEN=csrf_token,
            HTTP_ORIGIN="http://localhost:5173",
        )

        self.assertEqual(
            second_response.status_code,
            status.HTTP_204_NO_CONTENT,
        )

        cookie = second_response.cookies[
            settings.AUTH_REFRESH_COOKIE_NAME
        ]

        self.assertEqual(
            cookie.value,
            "",
        )

class SessionMobileLogoutAPITests(APITestCase):
    EMAIL = "logout.mobile@example.com"
    PASSWORD = "StrongPass-8472!x"

    def setUp(self):
        self.url = reverse(
            "accounts:session-mobile-logout"
        )

        self.adult = register_adult(
            email=self.EMAIL,
            alias="logout.mobile",
            password=self.PASSWORD,
        )

        self.tokens = issue_auth_tokens(
            user=self.adult
        )

    def test_valid_logout_returns_204(self):
        response = self.client.post(
            self.url,
            {
                "refresh": self.tokens.refresh,
            },
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_204_NO_CONTENT,
        )

    def test_logout_blacklists_refresh_token(self):
        refresh = RefreshToken(
            self.tokens.refresh
        )

        jti = refresh["jti"]

        self.assertFalse(
            BlacklistedToken.objects.filter(
                token__jti=jti
            ).exists()
        )

        response = self.client.post(
            self.url,
            {
                "refresh": self.tokens.refresh,
            },
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_204_NO_CONTENT,
        )

        self.assertTrue(
            BlacklistedToken.objects.filter(
                token__jti=jti
            ).exists()
        )

    def test_blacklisted_refresh_logout_is_idempotent(self):
        first_response = self.client.post(
            self.url,
            {
                "refresh": self.tokens.refresh,
            },
            format="json",
        )

        self.assertEqual(
            first_response.status_code,
            status.HTTP_204_NO_CONTENT,
        )

        second_response = self.client.post(
            self.url,
            {
                "refresh": self.tokens.refresh,
            },
            format="json",
        )

        self.assertEqual(
            second_response.status_code,
            status.HTTP_204_NO_CONTENT,
        )

    def test_invalid_refresh_logout_is_idempotent(self):
        response = self.client.post(
            self.url,
            {
                "refresh": "this-is-not-a-valid-jwt",
            },
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_204_NO_CONTENT,
        )

    def test_missing_refresh_returns_400(self):
        response = self.client.post(
            self.url,
            {},
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_400_BAD_REQUEST,
        )

        self.assertIn(
            "refresh",
            response.data,
        )

    def test_mobile_logout_does_not_require_csrf_or_set_cookie(self):
        csrf_client = APIClient(
            enforce_csrf_checks=True
        )

        response = csrf_client.post(
            self.url,
            {
                "refresh": self.tokens.refresh,
            },
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_204_NO_CONTENT,
        )

        self.assertNotIn(
            settings.AUTH_REFRESH_COOKIE_NAME,
            response.cookies,
        )

class ChildWebLoginAPITests(APITestCase):
    PIN = "482731"

    def setUp(self):
        self.client = APIClient(
            enforce_csrf_checks=True
        )

        self.csrf_url = reverse(
            "accounts:session-csrf"
        )

        self.login_url = reverse(
            "accounts:child-web-login"
        )

        self.child = register_child(
            alias="child.web",
            birth_date=date(2015, 6, 15),
            pin=self.PIN,
        )

    def _get_csrf_token(self):
        response = self.client.get(
            self.csrf_url
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_200_OK,
        )

        return response.json()["csrf_token"]

    def test_valid_login_returns_access_and_child(self):
        csrf_token = self._get_csrf_token()

        response = self.client.post(
            self.login_url,
            {
                "alias": "child.web",
                "pin": self.PIN,
            },
            format="json",
            HTTP_X_CSRFTOKEN=csrf_token,
            HTTP_ORIGIN="http://localhost:5173",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_200_OK,
        )

        self.assertIn(
            "access",
            response.data,
        )

        self.assertEqual(
            response.data["user"]["id"],
            str(self.child.id),
        )

        self.assertEqual(
            response.data["user"]["alias"],
            "child.web",
        )

        self.assertEqual(
            response.data["user"]["user_type"],
            UserType.CHILD,
        )

    def test_web_login_uses_httponly_refresh_cookie(self):
        csrf_token = self._get_csrf_token()

        response = self.client.post(
            self.login_url,
            {
                "alias": "child.web",
                "pin": self.PIN,
            },
            format="json",
            HTTP_X_CSRFTOKEN=csrf_token,
            HTTP_ORIGIN="http://localhost:5173",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_200_OK,
        )

        self.assertNotIn(
            "refresh",
            response.data,
        )

        self.assertIn(
            settings.AUTH_REFRESH_COOKIE_NAME,
            response.cookies,
        )

        cookie = response.cookies[
            settings.AUTH_REFRESH_COOKIE_NAME
        ]

        self.assertTrue(
            bool(cookie["httponly"])
        )

    def test_access_and_refresh_identify_child(self):
        csrf_token = self._get_csrf_token()

        response = self.client.post(
            self.login_url,
            {
                "alias": "child.web",
                "pin": self.PIN,
            },
            format="json",
            HTTP_X_CSRFTOKEN=csrf_token,
            HTTP_ORIGIN="http://localhost:5173",
        )

        access = AccessToken(
            response.data["access"]
        )

        refresh = RefreshToken(
            response.cookies[
                settings.AUTH_REFRESH_COOKIE_NAME
            ].value
        )

        self.assertEqual(
            str(access["user_id"]),
            str(self.child.id),
        )

        self.assertEqual(
            access["user_type"],
            UserType.CHILD,
        )

        self.assertEqual(
            str(refresh["user_id"]),
            str(self.child.id),
        )

        self.assertEqual(
            refresh["user_type"],
            UserType.CHILD,
        )

    def test_web_login_without_csrf_returns_403(self):
        response = self.client.post(
            self.login_url,
            {
                "alias": "child.web",
                "pin": self.PIN,
            },
            format="json",
            HTTP_ORIGIN="http://localhost:5173",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_403_FORBIDDEN,
        )

        self.assertNotIn(
            settings.AUTH_REFRESH_COOKIE_NAME,
            response.cookies,
        )

        self.child.child_credential.refresh_from_db()

        self.assertEqual(
            self.child.child_credential.failed_attempts,
            0,
        )

    def test_wrong_pin_returns_400_without_session(self):
        csrf_token = self._get_csrf_token()

        response = self.client.post(
            self.login_url,
            {
                "alias": "child.web",
                "pin": "928374",
            },
            format="json",
            HTTP_X_CSRFTOKEN=csrf_token,
            HTTP_ORIGIN="http://localhost:5173",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_400_BAD_REQUEST,
        )

        self.assertNotIn(
            "access",
            response.data,
        )

        self.assertNotIn(
            settings.AUTH_REFRESH_COOKIE_NAME,
            response.cookies,
        )

class ChildMobileLoginAPITests(APITestCase):
    PIN = "482731"
    WRONG_PIN = "928374"

    def setUp(self):
        self.login_url = reverse(
            "accounts:child-mobile-login"
        )

        self.child = register_child(
            alias="child.mobile",
            birth_date=date(2015, 6, 15),
            pin=self.PIN,
        )

    def test_valid_login_returns_access_refresh_and_child(self):
        response = self.client.post(
            self.login_url,
            {
                "alias": "child.mobile",
                "pin": self.PIN,
            },
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_200_OK,
        )

        self.assertIn("access", response.data)
        self.assertIn("refresh", response.data)
        self.assertIn("user", response.data)

        self.assertEqual(
            response.data["user"]["id"],
            str(self.child.id),
        )

        self.assertEqual(
            response.data["user"]["alias"],
            "child.mobile",
        )

        self.assertEqual(
            response.data["user"]["user_type"],
            UserType.CHILD,
        )

    def test_access_and_refresh_identify_child(self):
        response = self.client.post(
            self.login_url,
            {
                "alias": "child.mobile",
                "pin": self.PIN,
            },
            format="json",
        )

        access = AccessToken(
            response.data["access"]
        )

        refresh = RefreshToken(
            response.data["refresh"]
        )

        self.assertEqual(
            str(access["user_id"]),
            str(self.child.id),
        )

        self.assertEqual(
            access["user_type"],
            UserType.CHILD,
        )

        self.assertEqual(
            str(refresh["user_id"]),
            str(self.child.id),
        )

        self.assertEqual(
            refresh["user_type"],
            UserType.CHILD,
        )

    def test_mobile_login_does_not_set_refresh_cookie(self):
        response = self.client.post(
            self.login_url,
            {
                "alias": "child.mobile",
                "pin": self.PIN,
            },
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_200_OK,
        )

        self.assertNotIn(
            settings.AUTH_REFRESH_COOKIE_NAME,
            response.cookies,
        )

    def test_mobile_login_does_not_require_csrf(self):
        csrf_client = APIClient(
            enforce_csrf_checks=True
        )

        response = csrf_client.post(
            self.login_url,
            {
                "alias": "child.mobile",
                "pin": self.PIN,
            },
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_200_OK,
        )

    def test_wrong_pin_increments_failed_attempts(self):
        response = self.client.post(
            self.login_url,
            {
                "alias": "child.mobile",
                "pin": self.WRONG_PIN,
            },
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_400_BAD_REQUEST,
        )

        self.child.child_credential.refresh_from_db()

        self.assertEqual(
            self.child.child_credential.failed_attempts,
            1,
        )

    def test_five_failed_logins_lock_child(self):
        for _ in range(5):
            self.client.post(
                self.login_url,
                {
                    "alias": "child.mobile",
                    "pin": self.WRONG_PIN,
                },
                format="json",
            )

        self.child.child_credential.refresh_from_db()

        self.assertEqual(
            self.child.child_credential.failed_attempts,
            5,
        )

        self.assertTrue(
            self.child.child_credential.is_locked
        )

    def test_locked_child_cannot_login_with_correct_pin(self):
        for _ in range(5):
            self.client.post(
                self.login_url,
                {
                    "alias": "child.mobile",
                    "pin": self.WRONG_PIN,
                },
                format="json",
            )

        response = self.client.post(
            self.login_url,
            {
                "alias": "child.mobile",
                "pin": self.PIN,
            },
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_400_BAD_REQUEST,
        )

        self.assertNotIn(
            "access",
            response.data,
        )

        self.assertNotIn(
            "refresh",
            response.data,
        )

        self.assertEqual(
            str(response.data["non_field_errors"][0]),
            "Credenciales inválidas.",
        )

class ChildChangePinAPITests(APITestCase):
    CURRENT_PIN = "482731"
    NEW_PIN = "739284"
    WRONG_PIN = "928374"
    PASSWORD = "StrongPass-8472!x"

    def setUp(self):
        self.url = reverse(
            "accounts:child-change-pin"
        )

        self.child = register_child(
            alias="change.pin.api",
            birth_date=date(2015, 6, 15),
            pin=self.CURRENT_PIN,
        )

        self.adult = register_adult(
            email="change.pin.adult@example.com",
            alias="change.pin.adult",
            password=self.PASSWORD,
        )

    def _authenticate_as(self, user):
        tokens = issue_auth_tokens(
            user=user
        )

        self.client.credentials(
            HTTP_AUTHORIZATION=f"Bearer {tokens.access}"
        )

    def test_without_access_token_returns_401(self):
        response = self.client.post(
            self.url,
            {
                "current_pin": self.CURRENT_PIN,
                "new_pin": self.NEW_PIN,
            },
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_401_UNAUTHORIZED,
        )

    def test_invalid_access_token_returns_401(self):
        self.client.credentials(
            HTTP_AUTHORIZATION="Bearer invalid-token"
        )

        response = self.client.post(
            self.url,
            {
                "current_pin": self.CURRENT_PIN,
                "new_pin": self.NEW_PIN,
            },
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_401_UNAUTHORIZED,
        )

    def test_adult_access_token_returns_403(self):
        self._authenticate_as(
            self.adult
        )

        response = self.client.post(
            self.url,
            {
                "current_pin": self.CURRENT_PIN,
                "new_pin": self.NEW_PIN,
            },
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_403_FORBIDDEN,
        )

        self.child.child_credential.refresh_from_db()

        self.assertTrue(
            self.child.child_credential.check_pin(
                self.CURRENT_PIN
            )
        )

    def test_child_can_change_pin(self):
        self._authenticate_as(
            self.child
        )

        response = self.client.post(
            self.url,
            {
                "current_pin": self.CURRENT_PIN,
                "new_pin": self.NEW_PIN,
            },
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_204_NO_CONTENT,
        )

        self.child.child_credential.refresh_from_db()

        self.assertFalse(
            self.child.child_credential.check_pin(
                self.CURRENT_PIN
            )
        )

        self.assertTrue(
            self.child.child_credential.check_pin(
                self.NEW_PIN
            )
        )

    def test_wrong_current_pin_returns_400_and_increments_counter(self):
        self._authenticate_as(
            self.child
        )

        response = self.client.post(
            self.url,
            {
                "current_pin": self.WRONG_PIN,
                "new_pin": self.NEW_PIN,
            },
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_400_BAD_REQUEST,
        )

        self.assertIn(
            "current_pin",
            response.data,
        )

        self.child.child_credential.refresh_from_db()

        self.assertEqual(
            self.child.child_credential.failed_attempts,
            1,
        )

        self.assertTrue(
            self.child.child_credential.check_pin(
                self.CURRENT_PIN
            )
        )

    def test_trivial_new_pin_returns_400_and_preserves_current_pin(self):
        self._authenticate_as(
            self.child
        )

        response = self.client.post(
            self.url,
            {
                "current_pin": self.CURRENT_PIN,
                "new_pin": "123456",
            },
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_400_BAD_REQUEST,
        )

        self.assertIn(
            "new_pin",
            response.data,
        )

        self.child.child_credential.refresh_from_db()

        self.assertTrue(
            self.child.child_credential.check_pin(
                self.CURRENT_PIN
            )
        )

    def test_same_pin_returns_400(self):
        self._authenticate_as(
            self.child
        )

        response = self.client.post(
            self.url,
            {
                "current_pin": self.CURRENT_PIN,
                "new_pin": self.CURRENT_PIN,
            },
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_400_BAD_REQUEST,
        )

        self.assertIn(
            "new_pin",
            response.data,
        )