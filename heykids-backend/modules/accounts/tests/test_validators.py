from datetime import timedelta

from django.core.exceptions import ValidationError
from django.test import SimpleTestCase
from django.utils import timezone

from modules.accounts.validators import (
    normalize_alias,
    validate_alias,
    validate_birth_date,
    validate_child_pin,
)


class AliasValidatorTests(SimpleTestCase):
    def test_normalize_alias_strips_and_lowercases(self):
        self.assertEqual(
            normalize_alias("  Nico.Test  "),
            "nico.test",
        )

    def test_valid_alias_is_accepted(self):
        validate_alias("nico.test_27")

    def test_invalid_aliases_are_rejected(self):
        invalid_aliases = [
            "",
            "ab",
            "nico test",
            "nico@test",
            "nico-test",
            "Nico",
            "a" * 31,
        ]

        for alias in invalid_aliases:
            with self.subTest(alias=alias):
                with self.assertRaises(ValidationError):
                    validate_alias(alias)


class BirthDateValidatorTests(SimpleTestCase):
    def test_valid_birth_date_is_accepted(self):
        validate_birth_date(
            timezone.localdate() - timedelta(days=1)
        )

    def test_future_birth_date_is_rejected(self):
        with self.assertRaises(ValidationError):
            validate_birth_date(
                timezone.localdate() + timedelta(days=1)
            )

    def test_missing_birth_date_is_rejected(self):
        with self.assertRaises(ValidationError):
            validate_birth_date(None)


class ChildPinValidatorTests(SimpleTestCase):
    def test_valid_pin_is_accepted(self):
        validate_child_pin("482731")

    def test_invalid_pin_formats_are_rejected(self):
        invalid_pins = [
            "",
            "12345",
            "1234567",
            "12a456",
            "123 56",
        ]

        for pin in invalid_pins:
            with self.subTest(pin=pin):
                with self.assertRaises(ValidationError):
                    validate_child_pin(pin)

    def test_trivial_pins_are_rejected(self):
        trivial_pins = [
            "000000",
            "111111",
            "999999",
            "012345",
            "123456",
            "543210",
            "654321",
        ]

        for pin in trivial_pins:
            with self.subTest(pin=pin):
                with self.assertRaises(ValidationError):
                    validate_child_pin(pin)
