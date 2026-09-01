from datetime import date, timedelta
from unittest.mock import patch

from django.test import TestCase
from django.utils import timezone
from django.core.exceptions import ValidationError

from modules.accounts.exceptions import (
    ChildCredentialLockedError,
    ChildPinUnchangedError,
    InvalidAdultCredentialsError,
    InvalidChildCredentialsError,
)

from modules.accounts.services import (
    authenticate_adult,
    authenticate_child,
    change_child_pin,
    register_adult,
    register_child,
)

from modules.accounts.models import (
    ChildCredential,
    ChildProfile,
    User,
    UserType,
)

from modules.accounts.services import authenticate_child, register_child

class ChangeChildPinTests(TestCase):
    CURRENT_PIN = "482731"
    NEW_PIN = "739204"
    WRONG_PIN = "111222"

    def setUp(self):
        self.child = register_child(
            alias="child.changepin",
            birth_date=date(2015, 6, 15),
            pin=self.CURRENT_PIN,
        )

        self.credential = ChildCredential.objects.get(
            user=self.child,
        )

    def test_change_pin_replaces_current_pin(self):
        previous_hash = self.credential.pin_hash
        previous_changed_at = self.credential.pin_changed_at

        change_child_pin(
            child=self.child,
            current_pin=self.CURRENT_PIN,
            new_pin=self.NEW_PIN,
        )

        self.credential.refresh_from_db()

        self.assertNotEqual(
            self.credential.pin_hash,
            previous_hash,
        )
        self.assertGreaterEqual(
            self.credential.pin_changed_at,
            previous_changed_at,
        )

        self.assertFalse(
            self.credential.check_pin(self.CURRENT_PIN)
        )
        self.assertTrue(
            self.credential.check_pin(self.NEW_PIN)
        )

    def test_successful_change_resets_failed_attempts(self):
        self.credential.failed_attempts = 3
        self.credential.save(
            update_fields=[
                "failed_attempts",
                "updated_at",
            ]
        )

        change_child_pin(
            child=self.child,
            current_pin=self.CURRENT_PIN,
            new_pin=self.NEW_PIN,
        )

        self.credential.refresh_from_db()

        self.assertEqual(
            self.credential.failed_attempts,
            0,
        )
        self.assertIsNone(
            self.credential.locked_until,
        )

    def test_same_pin_is_rejected(self):
        with self.assertRaises(ChildPinUnchangedError):
            change_child_pin(
                child=self.child,
                current_pin=self.CURRENT_PIN,
                new_pin=self.CURRENT_PIN,
            )

        self.credential.refresh_from_db()

        self.assertTrue(
            self.credential.check_pin(self.CURRENT_PIN)
        )

    def test_wrong_current_pin_increments_failed_attempts(self):
        with self.assertRaises(InvalidChildCredentialsError):
            change_child_pin(
                child=self.child,
                current_pin=self.WRONG_PIN,
                new_pin=self.NEW_PIN,
            )

        self.credential.refresh_from_db()

        self.assertEqual(
            self.credential.failed_attempts,
            1,
        )
        self.assertTrue(
            self.credential.check_pin(self.CURRENT_PIN)
        )
        self.assertFalse(
            self.credential.check_pin(self.NEW_PIN)
        )

    def test_fifth_wrong_current_pin_locks_credential(self):
        for _ in range(4):
            with self.assertRaises(
                InvalidChildCredentialsError
            ):
                change_child_pin(
                    child=self.child,
                    current_pin=self.WRONG_PIN,
                    new_pin=self.NEW_PIN,
                )

        with self.assertRaises(ChildCredentialLockedError):
            change_child_pin(
                child=self.child,
                current_pin=self.WRONG_PIN,
                new_pin=self.NEW_PIN,
            )

        self.credential.refresh_from_db()

        self.assertEqual(
            self.credential.failed_attempts,
            ChildCredential.MAX_FAILED_ATTEMPTS,
        )
        self.assertTrue(
            self.credential.is_locked
        )

    def test_locked_credential_cannot_change_pin(self):
        self.credential.failed_attempts = (
            ChildCredential.MAX_FAILED_ATTEMPTS
        )
        self.credential.locked_until = (
            timezone.now() + timedelta(minutes=10)
        )
        self.credential.save(
            update_fields=[
                "failed_attempts",
                "locked_until",
                "updated_at",
            ]
        )

        locked_until_before = self.credential.locked_until

        with self.assertRaises(ChildCredentialLockedError):
            change_child_pin(
                child=self.child,
                current_pin=self.CURRENT_PIN,
                new_pin=self.NEW_PIN,
            )

        self.credential.refresh_from_db()

        self.assertTrue(
            self.credential.check_pin(self.CURRENT_PIN)
        )
        self.assertFalse(
            self.credential.check_pin(self.NEW_PIN)
        )
        self.assertEqual(
            self.credential.locked_until,
            locked_until_before,
        )

class RegisterAdultTests(TestCase):
    PASSWORD = "StrongPass-8472!x"

    def test_register_adult_creates_valid_adult(self):
        adult = register_adult(
            email="  NICO.ADULT@EXAMPLE.COM  ",
            alias="  Nico.Adult  ",
            password=self.PASSWORD,
        )

        self.assertEqual(adult.user_type, UserType.ADULT)
        self.assertEqual(
            adult.email,
            "nico.adult@example.com",
        )
        self.assertEqual(
            adult.alias,
            "nico.adult",
        )

        self.assertTrue(
            adult.has_usable_password()
        )
        self.assertTrue(
            adult.check_password(self.PASSWORD)
        )
        self.assertNotEqual(
            adult.password,
            self.PASSWORD,
        )

    def test_weak_password_is_rejected_and_registration_rolls_back(self):
        with self.assertRaises(ValidationError):
            register_adult(
                email="weak@example.com",
                alias="weak.adult",
                password="123456",
            )

        self.assertFalse(
            User.objects.filter(
                email="weak@example.com"
            ).exists()
        )

        self.assertFalse(
            User.objects.filter(
                alias="weak.adult"
            ).exists()
        )

    def test_duplicate_email_is_rejected(self):
        register_adult(
            email="duplicate@example.com",
            alias="adult.one",
            password=self.PASSWORD,
        )

        with self.assertRaises(ValidationError):
            register_adult(
                email="DUPLICATE@EXAMPLE.COM",
                alias="adult.two",
                password=self.PASSWORD,
            )

        self.assertEqual(
            User.objects.filter(
                email="duplicate@example.com"
            ).count(),
            1,
        )

    def test_duplicate_alias_is_rejected(self):
        register_adult(
            email="adult.one@example.com",
            alias="duplicate.adult",
            password=self.PASSWORD,
        )

        with self.assertRaises(ValidationError):
            register_adult(
                email="adult.two@example.com",
                alias="DUPLICATE.ADULT",
                password=self.PASSWORD,
            )

        self.assertEqual(
            User.objects.filter(
                alias="duplicate.adult"
            ).count(),
            1,
        )

    def test_registered_adult_is_active_by_default(self):
        adult = register_adult(
            email="active@example.com",
            alias="active.adult",
            password=self.PASSWORD,
        )

        self.assertTrue(adult.is_active)
        self.assertFalse(adult.is_staff)
        self.assertFalse(adult.is_superuser)

class AuthenticateAdultTests(TestCase):
    EMAIL = "adult.auth@example.com"
    PASSWORD = "StrongPass-8472!x"

    def setUp(self):
        self.adult = register_adult(
            email=self.EMAIL,
            alias="adult.auth",
            password=self.PASSWORD,
        )

    def test_correct_credentials_authenticate_adult(self):
        user = authenticate_adult(
            email=self.EMAIL,
            password=self.PASSWORD,
        )

        self.assertEqual(user.pk, self.adult.pk)
        self.assertEqual(user.user_type, UserType.ADULT)

    def test_email_is_case_insensitive_and_trimmed(self):
        user = authenticate_adult(
            email="  ADULT.AUTH@EXAMPLE.COM  ",
            password=self.PASSWORD,
        )

        self.assertEqual(user.pk, self.adult.pk)

    def test_wrong_password_is_rejected(self):
        with self.assertRaises(InvalidAdultCredentialsError):
            authenticate_adult(
                email=self.EMAIL,
                password="WrongPassword-9281!",
            )

    def test_unknown_email_is_rejected(self):
        with self.assertRaises(InvalidAdultCredentialsError):
            authenticate_adult(
                email="unknown@example.com",
                password=self.PASSWORD,
            )

    def test_inactive_adult_is_rejected(self):
        self.adult.is_active = False
        self.adult.save(
            update_fields=[
                "is_active",
                "updated_at",
            ]
        )

        with self.assertRaises(InvalidAdultCredentialsError):
            authenticate_adult(
                email=self.EMAIL,
                password=self.PASSWORD,
            )

    def test_missing_credentials_are_rejected(self):
        invalid_credentials = [
            ("", self.PASSWORD),
            (self.EMAIL, ""),
            ("", ""),
        ]

        for email, password in invalid_credentials:
            with self.subTest(email=email, password=bool(password)):
                with self.assertRaises(
                    InvalidAdultCredentialsError
                ):
                    authenticate_adult(
                        email=email,
                        password=password,
                    )

class RegisterChildTests(TestCase):
    PIN = "482731"

    def test_register_child_creates_complete_child_identity(self):
        child = register_child(
            alias="  Registered.Child  ",
            birth_date=date(2015, 6, 15),
            pin=self.PIN,
        )

        self.assertEqual(child.user_type, UserType.CHILD)
        self.assertEqual(child.alias, "registered.child")
        self.assertIsNone(child.email)
        self.assertFalse(child.has_usable_password())

        profile = ChildProfile.objects.get(user=child)
        credential = ChildCredential.objects.get(user=child)

        self.assertEqual(
            profile.birth_date,
            date(2015, 6, 15),
        )

        self.assertTrue(
            credential.check_pin(self.PIN)
        )

        self.assertEqual(User.objects.count(), 1)
        self.assertEqual(ChildProfile.objects.count(), 1)
        self.assertEqual(ChildCredential.objects.count(), 1)

    def test_register_child_never_stores_pin_in_plaintext(self):
        child = register_child(
            alias="secure.child",
            birth_date=date(2015, 6, 15),
            pin=self.PIN,
        )

        credential = ChildCredential.objects.get(user=child)

        self.assertNotEqual(
            credential.pin_hash,
            self.PIN,
        )
        self.assertTrue(
            credential.check_pin(self.PIN)
        )

    def test_invalid_pin_rolls_back_complete_registration(self):
        with self.assertRaises(ValidationError):
            register_child(
                alias="rollback.pin",
                birth_date=date(2015, 6, 15),
                pin="123456",
            )

        self.assertFalse(
            User.objects.filter(alias="rollback.pin").exists()
        )
        self.assertEqual(ChildProfile.objects.count(), 0)
        self.assertEqual(ChildCredential.objects.count(), 0)

    def test_future_birth_date_rolls_back_complete_registration(self):
        future_date = timezone.localdate() + timedelta(days=1)

        with self.assertRaises(ValidationError):
            register_child(
                alias="rollback.birthdate",
                birth_date=future_date,
                pin=self.PIN,
            )

        self.assertFalse(
            User.objects.filter(alias="rollback.birthdate").exists()
        )
        self.assertEqual(ChildProfile.objects.count(), 0)
        self.assertEqual(ChildCredential.objects.count(), 0)

class AuthenticateChildTests(TestCase):
    PIN = "482731"
    WRONG_PIN = "111222"

    def setUp(self):
        self.child = User.objects.create_child(
            alias="child.test",
        )

        self.credential = ChildCredential(
            user=self.child,
        )
        self.credential.set_pin(self.PIN)
        self.credential.full_clean()
        self.credential.save()

    def test_correct_pin_authenticates_child(self):
        user = authenticate_child(
            alias="child.test",
            pin=self.PIN,
        )

        self.assertEqual(user.pk, self.child.pk)

        self.credential.refresh_from_db()

        self.assertEqual(self.credential.failed_attempts, 0)
        self.assertIsNone(self.credential.locked_until)
        self.assertFalse(self.credential.is_locked)

    def test_alias_is_normalized_before_authentication(self):
        user = authenticate_child(
            alias="  CHILD.TEST  ",
            pin=self.PIN,
        )

        self.assertEqual(user.pk, self.child.pk)

    def test_wrong_pin_increments_failed_attempts(self):
        with self.assertRaises(InvalidChildCredentialsError):
            authenticate_child(
                alias="child.test",
                pin=self.WRONG_PIN,
            )

        self.credential.refresh_from_db()

        self.assertEqual(self.credential.failed_attempts, 1)
        self.assertIsNone(self.credential.locked_until)

    def test_correct_pin_resets_previous_failed_attempts(self):
        for _ in range(3):
            with self.assertRaises(InvalidChildCredentialsError):
                authenticate_child(
                    alias="child.test",
                    pin=self.WRONG_PIN,
                )

        self.credential.refresh_from_db()
        self.assertEqual(self.credential.failed_attempts, 3)

        user = authenticate_child(
            alias="child.test",
            pin=self.PIN,
        )

        self.assertEqual(user.pk, self.child.pk)

        self.credential.refresh_from_db()

        self.assertEqual(self.credential.failed_attempts, 0)
        self.assertIsNone(self.credential.locked_until)
        self.assertFalse(self.credential.is_locked)

    def test_fifth_failed_attempt_locks_credential(self):
        for _ in range(4):
            with self.assertRaises(InvalidChildCredentialsError):
                authenticate_child(
                    alias="child.test",
                    pin=self.WRONG_PIN,
                )

        with self.assertRaises(ChildCredentialLockedError):
            authenticate_child(
                alias="child.test",
                pin=self.WRONG_PIN,
            )

        self.credential.refresh_from_db()

        self.assertEqual(
            self.credential.failed_attempts,
            ChildCredential.MAX_FAILED_ATTEMPTS,
        )
        self.assertTrue(self.credential.is_locked)
        self.assertIsNotNone(self.credential.locked_until)

    def test_locked_credential_rejects_correct_pin(self):
        self.credential.failed_attempts = (
            ChildCredential.MAX_FAILED_ATTEMPTS
        )
        self.credential.locked_until = timezone.now() + timedelta(
            minutes=10
        )
        self.credential.save(
            update_fields=[
                "failed_attempts",
                "locked_until",
                "updated_at",
            ]
        )

        locked_until_before = self.credential.locked_until

        with self.assertRaises(ChildCredentialLockedError):
            authenticate_child(
                alias="child.test",
                pin=self.PIN,
            )

        self.credential.refresh_from_db()

        self.assertEqual(
            self.credential.failed_attempts,
            ChildCredential.MAX_FAILED_ATTEMPTS,
        )
        self.assertEqual(
            self.credential.locked_until,
            locked_until_before,
        )

    def test_expired_lock_allows_authentication(self):
        self.credential.failed_attempts = (
            ChildCredential.MAX_FAILED_ATTEMPTS
        )
        self.credential.locked_until = timezone.now() - timedelta(
            minutes=1
        )
        self.credential.save(
            update_fields=[
                "failed_attempts",
                "locked_until",
                "updated_at",
            ]
        )

        user = authenticate_child(
            alias="child.test",
            pin=self.PIN,
        )

        self.assertEqual(user.pk, self.child.pk)

        self.credential.refresh_from_db()

        self.assertEqual(self.credential.failed_attempts, 0)
        self.assertIsNone(self.credential.locked_until)
        self.assertFalse(self.credential.is_locked)

    def test_unknown_alias_returns_invalid_credentials(self):
        with self.assertRaises(InvalidChildCredentialsError):
            authenticate_child(
                alias="does.not.exist",
                pin=self.PIN,
            )
    def test_unknown_alias_performs_dummy_password_check(self):
        with patch(
            "modules.accounts.services.check_password",
            return_value=False,
        ) as mocked_check_password:
            with self.assertRaises(InvalidChildCredentialsError):
                authenticate_child(
                    alias="does.not.exist",
                    pin=self.PIN,
                )

        mocked_check_password.assert_called_once()

        checked_pin, checked_hash = mocked_check_password.call_args.args

        self.assertEqual(
            checked_pin,
            self.PIN,
        )

        self.assertTrue(
            checked_hash,
        )