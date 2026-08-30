from django.urls import reverse
from django.conf import settings

from rest_framework import status
from rest_framework.test import APITestCase
from rest_framework_simplejwt.tokens import AccessToken, RefreshToken

from modules.accounts.models import User, UserType
from modules.accounts.services import register_adult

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
