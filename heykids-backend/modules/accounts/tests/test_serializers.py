from django.test import TestCase

from modules.accounts.api.serializers import (
    AdultLoginSerializer,
    AdultRegisterSerializer,
    SessionLogoutSerializer,
    SessionRefreshSerializer,
)
from modules.accounts.models import User, UserType
from modules.accounts.tokens import issue_auth_tokens

from rest_framework.exceptions import ValidationError
from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken
from rest_framework_simplejwt.tokens import AccessToken, RefreshToken
from rest_framework_simplejwt.exceptions import InvalidToken

class AdultLoginSerializerTests(TestCase):
    EMAIL = "login.serializer@example.com"
    PASSWORD = "StrongPass-8472!x"

    def setUp(self):
        self.adult = User.objects.create_adult(
            email=self.EMAIL,
            alias="login.serializer",
            password=self.PASSWORD,
        )

    def test_valid_credentials_return_authenticated_user(self):
        serializer = AdultLoginSerializer(
            data={
                "email": self.EMAIL,
                "password": self.PASSWORD,
            }
        )

        self.assertTrue(
            serializer.is_valid(),
            serializer.errors,
        )

        self.assertEqual(
            serializer.validated_data["user"].pk,
            self.adult.pk,
        )

    def test_email_is_case_insensitive(self):
        serializer = AdultLoginSerializer(
            data={
                "email": "LOGIN.SERIALIZER@EXAMPLE.COM",
                "password": self.PASSWORD,
            }
        )

        self.assertTrue(
            serializer.is_valid(),
            serializer.errors,
        )

        self.assertEqual(
            serializer.validated_data["user"].pk,
            self.adult.pk,
        )

    def test_wrong_password_returns_generic_error(self):
        serializer = AdultLoginSerializer(
            data={
                "email": self.EMAIL,
                "password": "WrongPassword-9281!",
            }
        )

        self.assertFalse(serializer.is_valid())

        self.assertIn(
            "non_field_errors",
            serializer.errors,
        )

    def test_unknown_email_returns_same_generic_error(self):
        serializer = AdultLoginSerializer(
            data={
                "email": "unknown@example.com",
                "password": self.PASSWORD,
            }
        )

        self.assertFalse(serializer.is_valid())

        self.assertIn(
            "non_field_errors",
            serializer.errors,
        )

    def test_inactive_adult_is_rejected(self):
        self.adult.is_active = False
        self.adult.save(
            update_fields=[
                "is_active",
                "updated_at",
            ]
        )

        serializer = AdultLoginSerializer(
            data={
                "email": self.EMAIL,
                "password": self.PASSWORD,
            }
        )

        self.assertFalse(serializer.is_valid())

        self.assertIn(
            "non_field_errors",
            serializer.errors,
        )

    def test_password_is_never_exposed_in_serialized_data(self):
        serializer = AdultLoginSerializer(
            data={
                "email": self.EMAIL,
                "password": self.PASSWORD,
            }
        )

        self.assertTrue(
            serializer.is_valid(),
            serializer.errors,
        )

        self.assertTrue(
            serializer.fields["password"].write_only
        )

class AdultRegisterSerializerTests(TestCase):
    PASSWORD = "StrongPass-8472!x"

    def test_valid_payload_registers_adult(self):
        serializer = AdultRegisterSerializer(
            data={
                "email": "adult.api@example.com",
                "alias": "adult.api",
                "password": self.PASSWORD,
            }
        )

        self.assertTrue(
            serializer.is_valid(),
            serializer.errors,
        )

        adult = serializer.save()

        self.assertEqual(
            adult.user_type,
            UserType.ADULT,
        )
        self.assertEqual(
            adult.email,
            "adult.api@example.com",
        )
        self.assertEqual(
            adult.alias,
            "adult.api",
        )
        self.assertTrue(
            adult.check_password(self.PASSWORD)
        )

    def test_password_is_not_exposed_in_response_data(self):
        serializer = AdultRegisterSerializer(
            data={
                "email": "private.api@example.com",
                "alias": "private.api",
                "password": self.PASSWORD,
            }
        )

        self.assertTrue(
            serializer.is_valid(),
            serializer.errors,
        )

        serializer.save()

        self.assertNotIn(
            "password",
            serializer.data,
        )

        self.assertIn(
            "id",
            serializer.data,
        )
        self.assertIn(
            "email",
            serializer.data,
        )
        self.assertIn(
            "alias",
            serializer.data,
        )
        self.assertEqual(
            serializer.data["user_type"],
            UserType.ADULT,
        )

    def test_invalid_email_format_is_rejected(self):
        serializer = AdultRegisterSerializer(
            data={
                "email": "not-an-email",
                "alias": "adult.api",
                "password": self.PASSWORD,
            }
        )

        self.assertFalse(serializer.is_valid())
        self.assertIn(
            "email",
            serializer.errors,
        )

    def test_missing_required_fields_are_rejected(self):
        serializer = AdultRegisterSerializer(
            data={}
        )

        self.assertFalse(serializer.is_valid())

        self.assertIn(
            "email",
            serializer.errors,
        )
        self.assertIn(
            "alias",
            serializer.errors,
        )
        self.assertIn(
            "password",
            serializer.errors,
        )

    def test_weak_password_is_rejected_on_save(self):
        serializer = AdultRegisterSerializer(
            data={
                "email": "weak.api@example.com",
                "alias": "weak.api",
                "password": "123456",
            }
        )

        self.assertTrue(
            serializer.is_valid(),
            serializer.errors,
        )

        with self.assertRaises(ValidationError):
            serializer.save()

        self.assertFalse(
            User.objects.filter(
                email="weak.api@example.com"
            ).exists()
        )

    def test_duplicate_email_is_rejected_on_save(self):
        User.objects.create_adult(
            email="duplicate.api@example.com",
            alias="duplicate.one",
            password=self.PASSWORD,
        )

        serializer = AdultRegisterSerializer(
            data={
                "email": "DUPLICATE.API@EXAMPLE.COM",
                "alias": "duplicate.two",
                "password": self.PASSWORD,
            }
        )

        self.assertTrue(
            serializer.is_valid(),
            serializer.errors,
        )

        with self.assertRaises(ValidationError):
            serializer.save()

    def test_duplicate_alias_is_rejected_on_save(self):
        User.objects.create_adult(
            email="duplicate.one@example.com",
            alias="duplicate.api",
            password=self.PASSWORD,
        )

        serializer = AdultRegisterSerializer(
            data={
                "email": "duplicate.two@example.com",
                "alias": "DUPLICATE.API",
                "password": self.PASSWORD,
            }
        )

        self.assertTrue(
            serializer.is_valid(),
            serializer.errors,
        )

        with self.assertRaises(ValidationError):
            serializer.save()

class SessionRefreshSerializerTests(TestCase):
    PASSWORD = "StrongPass-8472!x"

    def setUp(self):
        self.adult = User.objects.create_adult(
            email="refresh.serializer@example.com",
            alias="refresh.serializer",
            password=self.PASSWORD,
        )

        self.tokens = issue_auth_tokens(
            user=self.adult
        )

    def test_valid_refresh_returns_new_access_and_refresh(self):
        serializer = SessionRefreshSerializer(
            data={
                "refresh": self.tokens.refresh,
            }
        )

        self.assertTrue(
            serializer.is_valid(),
            serializer.errors,
        )

        self.assertIn(
            "access_token",
            serializer.validated_data,
        )
        self.assertIn(
            "refresh_token",
            serializer.validated_data,
        )

    def test_refresh_token_is_rotated(self):
        serializer = SessionRefreshSerializer(
            data={
                "refresh": self.tokens.refresh,
            }
        )

        self.assertTrue(
            serializer.is_valid(),
            serializer.errors,
        )

        self.assertNotEqual(
            serializer.validated_data["refresh_token"],
            self.tokens.refresh,
        )

    def test_old_refresh_is_blacklisted_after_rotation(self):
        old_refresh = RefreshToken(
            self.tokens.refresh
        )

        old_jti = old_refresh["jti"]

        serializer = SessionRefreshSerializer(
            data={
                "refresh": self.tokens.refresh,
            }
        )

        self.assertTrue(
            serializer.is_valid(),
            serializer.errors,
        )

        self.assertTrue(
            BlacklistedToken.objects.filter(
                token__jti=old_jti
            ).exists()
        )

    def test_new_tokens_preserve_user_identity_and_type(self):
        serializer = SessionRefreshSerializer(
            data={
                "refresh": self.tokens.refresh,
            }
        )

        self.assertTrue(
            serializer.is_valid(),
            serializer.errors,
        )

        access = AccessToken(
            serializer.validated_data["access_token"]
        )

        refresh = RefreshToken(
            serializer.validated_data["refresh_token"]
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

    def test_blacklisted_refresh_cannot_be_used_again(self):
        first = SessionRefreshSerializer(
            data={
                "refresh": self.tokens.refresh,
            }
        )

        self.assertTrue(
            first.is_valid(),
            first.errors,
        )

        second = SessionRefreshSerializer(
            data={
                "refresh": self.tokens.refresh,
            }
        )

        with self.assertRaises(InvalidToken):
            second.is_valid(
                raise_exception=True
            )

class SessionLogoutSerializerTests(TestCase):
    PASSWORD = "StrongPass-8472!x"

    def setUp(self):
        self.adult = User.objects.create_adult(
            email="logout.serializer@example.com",
            alias="logout.serializer",
            password=self.PASSWORD,
        )

        self.tokens = issue_auth_tokens(
            user=self.adult
        )

    def test_valid_refresh_is_blacklisted(self):
        refresh = RefreshToken(
            self.tokens.refresh
        )

        jti = refresh["jti"]

        self.assertFalse(
            BlacklistedToken.objects.filter(
                token__jti=jti
            ).exists()
        )

        serializer = SessionLogoutSerializer(
            data={
                "refresh": self.tokens.refresh,
            }
        )

        self.assertTrue(
            serializer.is_valid(),
            serializer.errors,
        )

        self.assertTrue(
            BlacklistedToken.objects.filter(
                token__jti=jti
            ).exists()
        )

    def test_blacklisted_refresh_cannot_be_used_for_refresh(self):
        logout = SessionLogoutSerializer(
            data={
                "refresh": self.tokens.refresh,
            }
        )

        self.assertTrue(
            logout.is_valid(),
            logout.errors,
        )

        refresh = SessionRefreshSerializer(
            data={
                "refresh": self.tokens.refresh,
            }
        )

        with self.assertRaises(InvalidToken):
            refresh.is_valid(
                raise_exception=True
            )

    def test_invalid_refresh_raises_invalid_token(self):
        serializer = SessionLogoutSerializer(
            data={
                "refresh": "this-is-not-a-valid-jwt",
            }
        )

        with self.assertRaises(InvalidToken):
            serializer.is_valid(
                raise_exception=True
            )

    def test_missing_refresh_is_validation_error(self):
        serializer = SessionLogoutSerializer(
            data={}
        )

        self.assertFalse(
            serializer.is_valid()
        )

        self.assertIn(
            "refresh",
            serializer.errors,
        )