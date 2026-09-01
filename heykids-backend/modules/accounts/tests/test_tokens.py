from datetime import date

from django.test import TestCase
from rest_framework_simplejwt.token_blacklist.models import OutstandingToken
from rest_framework_simplejwt.tokens import AccessToken, RefreshToken

from modules.accounts.models import UserType
from modules.accounts.services import register_adult, register_child
from modules.accounts.tokens import issue_auth_tokens


class AuthTokenTests(TestCase):
    ADULT_PASSWORD = "StrongPass-8472!x"
    CHILD_PIN = "482731"

    def test_issue_tokens_for_adult(self):
        adult = register_adult(
            email="token.adult@example.com",
            alias="token.adult",
            password=self.ADULT_PASSWORD,
        )

        tokens = issue_auth_tokens(user=adult)

        access = AccessToken(tokens.access)
        refresh = RefreshToken(tokens.refresh)

        self.assertEqual(
            str(access["user_id"]),
            str(adult.id),
        )
        self.assertEqual(
            access["user_type"],
            UserType.ADULT,
        )
        self.assertEqual(
            access["token_type"],
            "access",
        )

        self.assertEqual(
            str(refresh["user_id"]),
            str(adult.id),
        )
        self.assertEqual(
            refresh["user_type"],
            UserType.ADULT,
        )
        self.assertEqual(
            refresh["token_type"],
            "refresh",
        )

    def test_issue_tokens_for_child(self):
        child = register_child(
            alias="token.child",
            birth_date=date(2015, 6, 15),
            pin=self.CHILD_PIN,
        )

        tokens = issue_auth_tokens(user=child)

        access = AccessToken(tokens.access)
        refresh = RefreshToken(tokens.refresh)

        self.assertEqual(
            str(access["user_id"]),
            str(child.id),
        )
        self.assertEqual(
            access["user_type"],
            UserType.CHILD,
        )

        self.assertEqual(
            str(refresh["user_id"]),
            str(child.id),
        )
        self.assertEqual(
            refresh["user_type"],
            UserType.CHILD,
        )

    def test_refresh_is_registered_as_outstanding_token(self):
        adult = register_adult(
            email="outstanding@example.com",
            alias="outstanding.adult",
            password=self.ADULT_PASSWORD,
        )

        self.assertEqual(
            OutstandingToken.objects.count(),
            0,
        )

        tokens = issue_auth_tokens(user=adult)
        refresh = RefreshToken(tokens.refresh)

        self.assertEqual(
            OutstandingToken.objects.count(),
            1,
        )

        outstanding = OutstandingToken.objects.get()

        self.assertEqual(
            outstanding.user_id,
            adult.id,
        )
        self.assertEqual(
            outstanding.jti,
            refresh["jti"],
        )

    def test_inactive_user_cannot_receive_tokens(self):
        adult = register_adult(
            email="inactive.token@example.com",
            alias="inactive.token",
            password=self.ADULT_PASSWORD,
        )

        adult.is_active = False
        adult.save(
            update_fields=[
                "is_active",
                "updated_at",
            ]
        )

        with self.assertRaises(ValueError):
            issue_auth_tokens(user=adult)

        self.assertEqual(
            OutstandingToken.objects.count(),
            0,
        )

    def test_tokens_do_not_expose_unnecessary_user_data(self):
        adult = register_adult(
            email="private@example.com",
            alias="private.adult",
            password=self.ADULT_PASSWORD,
        )

        tokens = issue_auth_tokens(user=adult)

        access = AccessToken(tokens.access)
        refresh = RefreshToken(tokens.refresh)

        forbidden_claims = {
            "email",
            "alias",
            "birth_date",
            "pin",
            "pin_hash",
            "family",
            "supervision_level",
            "risk",
        }

        for claim in forbidden_claims:
            with self.subTest(claim=claim):
                self.assertNotIn(claim, access)
                self.assertNotIn(claim, refresh)
