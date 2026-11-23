"""Regresión CP-03: política de registro adulto."""

from django.conf import settings
from django.core.exceptions import ValidationError as DjangoValidationError
from django.test import TestCase
from rest_framework.exceptions import ValidationError as DRFValidationError

from modules.accounts.api.serializers import AdultRegisterSerializer
from modules.accounts.models import User
from modules.accounts.services import register_adult


class PasswordPolicyCP03Tests(TestCase):
    def _assert_password_rejected(self, password, expected_message):
        email = "cp03.rejected@example.com"

        serializer = AdultRegisterSerializer(
            data={
                "email": email,
                "alias": "cp03.rejected",
                "password": password,
            }
        )

        self.assertTrue(serializer.is_valid(), serializer.errors)

        with self.assertRaises(DRFValidationError) as caught:
            serializer.save()

        errors = caught.exception.detail

        self.assertIn("password", errors)
        self.assertNotIn("non_field_errors", errors)

        messages = " ".join(
            str(message) for message in errors["password"]
        )

        self.assertIn(expected_message, messages)
        self.assertFalse(User.objects.filter(email=email).exists())

    def test_cp03_missing_uppercase(self):
        self._assert_password_rejected(
            "miclavesegura2026!",
            "mayúscula",
        )

    def test_cp03_missing_digit(self):
        self._assert_password_rejected(
            "MiClaveSegura!",
            "número",
        )

    def test_cp03_minimum_length(self):
        self._assert_password_rejected(
            "Clave1",
            "contraseña",
        )

    def test_cp03_valid_password_registers_adult(self):
        serializer = AdultRegisterSerializer(
            data={
                "email": "cp03.valid@example.com",
                "alias": "cp03.valid",
                "password": "UnaClaveFuerte2026!X",
            }
        )

        self.assertTrue(serializer.is_valid(), serializer.errors)

        adult = serializer.save()

        self.assertTrue(adult.check_password("UnaClaveFuerte2026!X"))
        self.assertEqual(adult.user_type, "ADULT")

    def test_cp03_service_errors_identify_password(self):
        with self.assertRaises(DjangoValidationError) as caught:
            register_adult(
                email="cp03.service@example.com",
                alias="cp03.service",
                password="sinmayuscula2026",
            )

        self.assertIn("password", caught.exception.message_dict)
        self.assertFalse(
            User.objects.filter(
                email="cp03.service@example.com"
            ).exists()
        )

    def test_cp03_default_language_is_spanish_argentina(self):
        self.assertEqual(settings.LANGUAGE_CODE, "es-ar")
