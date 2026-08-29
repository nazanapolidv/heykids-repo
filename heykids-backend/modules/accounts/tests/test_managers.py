from django.test import TestCase

from modules.accounts.models import User, UserType


class UserManagerTests(TestCase):
    def test_create_adult_creates_valid_adult(self):
        user = User.objects.create_adult(
            email="  Nico.Test@Example.com  ",
            alias="  Nico.Test  ",
            password="TestPassword123!",
        )

        self.assertEqual(user.user_type, UserType.ADULT)
        self.assertEqual(user.email, "nico.test@example.com")
        self.assertEqual(user.alias, "nico.test")
        self.assertTrue(user.has_usable_password())
        self.assertTrue(user.check_password("TestPassword123!"))
        self.assertTrue(user.is_active)
        self.assertFalse(user.is_staff)

    def test_create_adult_requires_email(self):
        with self.assertRaises(ValueError):
            User.objects.create_adult(
                email="",
                alias="adult.test",
                password="TestPassword123!",
            )

    def test_create_adult_requires_password(self):
        with self.assertRaises(ValueError):
            User.objects.create_adult(
                email="adult@example.com",
                alias="adult.test",
                password="",
            )

    def test_create_child_creates_valid_child(self):
        user = User.objects.create_child(
            alias="  Child.Test  ",
        )

        self.assertEqual(user.user_type, UserType.CHILD)
        self.assertIsNone(user.email)
        self.assertEqual(user.alias, "child.test")
        self.assertFalse(user.has_usable_password())
        self.assertTrue(user.is_active)
        self.assertFalse(user.is_staff)

    def test_create_user_can_create_adult(self):
        user = User.objects.create_user(
            user_type=UserType.ADULT,
            email="generic.adult@example.com",
            alias="generic.adult",
            password="TestPassword123!",
        )

        self.assertEqual(user.user_type, UserType.ADULT)
        self.assertEqual(
            user.email,
            "generic.adult@example.com",
        )
        self.assertTrue(user.check_password("TestPassword123!"))

    def test_create_user_can_create_child(self):
        user = User.objects.create_user(
            user_type=UserType.CHILD,
            alias="generic.child",
        )

        self.assertEqual(user.user_type, UserType.CHILD)
        self.assertIsNone(user.email)
        self.assertFalse(user.has_usable_password())

    def test_create_user_rejects_child_with_email(self):
        with self.assertRaises(ValueError):
            User.objects.create_user(
                user_type=UserType.CHILD,
                alias="child.email",
                email="child@example.com",
            )

    def test_create_user_rejects_child_with_password(self):
        with self.assertRaises(ValueError):
            User.objects.create_user(
                user_type=UserType.CHILD,
                alias="child.password",
                password="TestPassword123!",
            )

    def test_create_user_rejects_invalid_user_type(self):
        with self.assertRaises(ValueError):
            User.objects.create_user(
                user_type="INVALID",
                alias="invalid.type",
            )

    def test_create_superuser_creates_adult_superuser(self):
        user = User.objects.create_superuser(
            email="admin@example.com",
            alias="admin.test",
            password="AdminPassword123!",
        )

        self.assertEqual(user.user_type, UserType.ADULT)
        self.assertTrue(user.is_staff)
        self.assertTrue(user.is_superuser)
        self.assertTrue(user.is_active)
        self.assertTrue(user.check_password("AdminPassword123!"))

    def test_create_superuser_rejects_false_staff(self):
        with self.assertRaises(ValueError):
            User.objects.create_superuser(
                email="admin@example.com",
                alias="admin.test",
                password="AdminPassword123!",
                is_staff=False,
            )

    def test_create_superuser_rejects_false_superuser(self):
        with self.assertRaises(ValueError):
            User.objects.create_superuser(
                email="admin@example.com",
                alias="admin.test",
                password="AdminPassword123!",
                is_superuser=False,
            )

    def test_create_superuser_requires_password(self):
        with self.assertRaises(ValueError):
            User.objects.create_superuser(
                email="admin@example.com",
                alias="admin.test",
                password=None,
            )
