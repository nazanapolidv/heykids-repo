"""Pruebas API de identidad de sesión actual."""

from django.urls import reverse

from rest_framework import status
from rest_framework.test import APITestCase
from rest_framework_simplejwt.tokens import AccessToken

from modules.accounts.models import User, UserType


class CurrentUserAPITests(APITestCase):
    def setUp(self):
        self.url = reverse("accounts:session-me")

        self.adult = User.objects.create_adult(
            email="me.adult@example.com",
            alias="me.adult",
            password="SecurePassword123!",
        )

        self.child = User.objects.create_child(
            alias="me.child",
        )

    def authenticate(self, user):
        self.client.credentials(
            HTTP_AUTHORIZATION=(
                f"Bearer {AccessToken.for_user(user)}"
            )
        )

    def test_adult_gets_minimal_identity(self):
        self.authenticate(self.adult)

        response = self.client.get(self.url)

        self.assertEqual(
            response.status_code,
            status.HTTP_200_OK,
        )
        self.assertEqual(
            response.data,
            {
                "id": str(self.adult.pk),
                "alias": "me.adult",
                "user_type": UserType.ADULT,
            },
        )

    def test_child_gets_minimal_identity(self):
        self.authenticate(self.child)

        response = self.client.get(self.url)

        self.assertEqual(
            response.status_code,
            status.HTTP_200_OK,
        )
        self.assertEqual(
            response.data,
            {
                "id": str(self.child.pk),
                "alias": "me.child",
                "user_type": UserType.CHILD,
            },
        )

    def test_missing_token_is_rejected(self):
        response = self.client.get(self.url)

        self.assertEqual(
            response.status_code,
            status.HTTP_401_UNAUTHORIZED,
        )

    def test_invalid_token_is_rejected(self):
        self.client.credentials(
            HTTP_AUTHORIZATION="Bearer invalid-token"
        )

        response = self.client.get(self.url)

        self.assertEqual(
            response.status_code,
            status.HTTP_401_UNAUTHORIZED,
        )

    def test_inactive_account_is_rejected(self):
        self.authenticate(self.adult)

        self.adult.is_active = False
        self.adult.save(update_fields=["is_active"])

        response = self.client.get(self.url)

        self.assertEqual(
            response.status_code,
            status.HTTP_401_UNAUTHORIZED,
        )

    def test_alias_is_read_from_current_user_record(self):
        self.authenticate(self.adult)

        self.adult.alias = "me.adult.updated"
        self.adult.save(update_fields=["alias"])

        response = self.client.get(self.url)

        self.assertEqual(
            response.status_code,
            status.HTTP_200_OK,
        )
        self.assertEqual(
            response.data["alias"],
            "me.adult.updated",
        )

    def test_response_is_not_cacheable(self):
        self.authenticate(self.adult)

        response = self.client.get(self.url)

        self.assertEqual(
            response.status_code,
            status.HTTP_200_OK,
        )
        self.assertIn(
            "no-store",
            response["Cache-Control"],
        )
        self.assertEqual(
            response["Pragma"],
            "no-cache",
        )
