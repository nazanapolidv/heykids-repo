from datetime import date

from django.test import TestCase
from rest_framework.test import APIRequestFactory

from modules.accounts.permissions import IsAdult, IsChild
from modules.accounts.services import register_adult, register_child


class AccountPermissionTests(TestCase):
    PASSWORD = "StrongPass-8472!x"
    PIN = "482731"

    def setUp(self):
        self.factory = APIRequestFactory()

        self.adult = register_adult(
            email="permission.adult@example.com",
            alias="permission.adult",
            password=self.PASSWORD,
        )

        self.child = register_child(
            alias="permission.child",
            birth_date=date(2015, 6, 15),
            pin=self.PIN,
        )

    def test_is_adult_allows_adult(self):
        request = self.factory.get("/")
        request.user = self.adult

        self.assertTrue(
            IsAdult().has_permission(request, None)
        )

    def test_is_adult_rejects_child(self):
        request = self.factory.get("/")
        request.user = self.child

        self.assertFalse(
            IsAdult().has_permission(request, None)
        )

    def test_is_child_allows_child(self):
        request = self.factory.get("/")
        request.user = self.child

        self.assertTrue(
            IsChild().has_permission(request, None)
        )

    def test_is_child_rejects_adult(self):
        request = self.factory.get("/")
        request.user = self.adult

        self.assertFalse(
            IsChild().has_permission(request, None)
        )
