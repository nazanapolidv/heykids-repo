from datetime import date, timedelta

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.test import TestCase
from django.utils import timezone

from modules.accounts.models import (
    ChildCredential,
    ChildProfile,
    User,
    UserType,
)


class UserModelTests(TestCase):
    def test_full_clean_normalizes_alias_and_email(self):
        user = User(
            user_type=UserType.ADULT,
            email="MODEL.TEST@EXAMPLE.COM",
            alias="  Model.Test  ",
        )
        user.set_password("TestPassword123!")

        user.full_clean()

        self.assertEqual(user.alias, "model.test")
        self.assertEqual(user.email, "model.test@example.com")

    def test_adult_without_email_is_rejected(self):
        user = User(
            user_type=UserType.ADULT,
            email=None,
            alias="adult.noemail",
        )
        user.set_password("TestPassword123!")

        with self.assertRaises(ValidationError):
            user.full_clean()

    def test_child_with_email_is_rejected(self):
        user = User(
            user_type=UserType.CHILD,
            email="child@example.com",
            alias="child.email",
        )
        user.set_unusable_password()

        with self.assertRaises(ValidationError):
            user.full_clean()

    def test_child_with_usable_password_is_rejected(self):
        user = User(
            user_type=UserType.CHILD,
            email=None,
            alias="child.password",
        )
        user.set_password("TestPassword123!")

        with self.assertRaises(ValidationError):
            user.full_clean()


class UserDatabaseConstraintTests(TestCase):
    def test_database_rejects_case_insensitive_alias_duplicate(self):
        first = User(
            user_type=UserType.CHILD,
            email=None,
            alias="dbalias.test",
        )
        first.set_unusable_password()
        first.save()

        second = User(
            user_type=UserType.CHILD,
            email=None,
            alias="DBALIAS.TEST",
        )
        second.set_unusable_password()

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                second.save()

    def test_database_rejects_case_insensitive_email_duplicate(self):
        first = User(
            user_type=UserType.ADULT,
            email="dbemail@example.com",
            alias="dbemail.one",
        )
        first.set_password("TestPassword123!")
        first.save()

        second = User(
            user_type=UserType.ADULT,
            email="DBEMAIL@EXAMPLE.COM",
            alias="dbemail.two",
        )
        second.set_password("TestPassword456!")

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                second.save()

    def test_database_rejects_adult_without_email(self):
        user = User(
            user_type=UserType.ADULT,
            email=None,
            alias="db.adult.noemail",
        )
        user.set_password("TestPassword123!")

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                user.save()

    def test_database_rejects_child_with_email(self):
        user = User(
            user_type=UserType.CHILD,
            email="dbchild@example.com",
            alias="db.child.email",
        )
        user.set_unusable_password()

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                user.save()


class ChildProfileTests(TestCase):
    def test_valid_child_profile_is_accepted(self):
        child = User.objects.create_child(
            alias="profile.child",
        )

        profile = ChildProfile(
            user=child,
            birth_date=date(2015, 6, 15),
        )

        profile.full_clean()
        profile.save()

        self.assertEqual(profile.user, child)
        self.assertEqual(profile.birth_date, date(2015, 6, 15))

    def test_adult_child_profile_is_rejected(self):
        adult = User.objects.create_adult(
            email="profile.adult@example.com",
            alias="profile.adult",
            password="TestPassword123!",
        )

        profile = ChildProfile(
            user=adult,
            birth_date=date(1990, 1, 1),
        )

        with self.assertRaises(ValidationError):
            profile.full_clean()

    def test_future_birth_date_is_rejected(self):
        child = User.objects.create_child(
            alias="profile.future",
        )

        profile = ChildProfile(
            user=child,
            birth_date=timezone.localdate() + timedelta(days=1),
        )

        with self.assertRaises(ValidationError):
            profile.full_clean()


class ChildCredentialTests(TestCase):
    PIN = "482731"

    def test_pin_is_hashed_and_can_be_verified(self):
        child = User.objects.create_child(
            alias="credential.child",
        )

        credential = ChildCredential(
            user=child,
        )
        credential.set_pin(self.PIN)
        credential.full_clean()
        credential.save()

        credential.refresh_from_db()

        self.assertNotEqual(credential.pin_hash, self.PIN)
        self.assertTrue(credential.check_pin(self.PIN))
        self.assertFalse(credential.check_pin("111222"))

    def test_adult_child_credential_is_rejected(self):
        adult = User.objects.create_adult(
            email="credential.adult@example.com",
            alias="credential.adult",
            password="TestPassword123!",
        )

        credential = ChildCredential(
            user=adult,
        )
        credential.set_pin(self.PIN)

        with self.assertRaises(ValidationError):
            credential.full_clean()

    def test_database_rejects_more_than_five_failed_attempts(self):
        child = User.objects.create_child(
            alias="credential.attempts",
        )

        credential = ChildCredential(
            user=child,
            failed_attempts=6,
        )
        credential.set_pin(self.PIN)

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                credential.save()
