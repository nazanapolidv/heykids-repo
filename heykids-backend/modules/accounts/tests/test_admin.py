from django.contrib import admin
from django.test import RequestFactory, TestCase
from django.urls import reverse

from modules.accounts.admin_forms import AdminAdultCreationForm
from modules.accounts.models import (
    ChildCredential,
    ChildProfile,
    User,
    UserType,
)


class AdminAdultCreationFormTests(TestCase):
    PASSWORD = "AdminTestPassword123!"

    def test_valid_form_creates_adult_with_hashed_password(self):
        form = AdminAdultCreationForm(
            data={
                "email": "  ADMIN.TEST@EXAMPLE.COM  ",
                "alias": "  Admin.Test  ",
                "password1": self.PASSWORD,
                "password2": self.PASSWORD,
            }
        )

        self.assertTrue(form.is_valid(), form.errors)

        user = form.save()

        self.assertEqual(user.user_type, UserType.ADULT)
        self.assertEqual(user.email, "admin.test@example.com")
        self.assertEqual(user.alias, "admin.test")
        self.assertNotEqual(user.password, self.PASSWORD)
        self.assertTrue(user.check_password(self.PASSWORD))

    def test_password_mismatch_is_rejected(self):
        form = AdminAdultCreationForm(
            data={
                "email": "admin@example.com",
                "alias": "admin.test",
                "password1": self.PASSWORD,
                "password2": "DifferentPassword123!",
            }
        )

        self.assertFalse(form.is_valid())
        self.assertIn("password2", form.errors)

    def test_duplicate_email_is_rejected_case_insensitively(self):
        User.objects.create_adult(
            email="admin@example.com",
            alias="admin.one",
            password=self.PASSWORD,
        )

        form = AdminAdultCreationForm(
            data={
                "email": "ADMIN@EXAMPLE.COM",
                "alias": "admin.two",
                "password1": self.PASSWORD,
                "password2": self.PASSWORD,
            }
        )

        self.assertFalse(form.is_valid())
        self.assertIn("email", form.errors)

    def test_duplicate_alias_is_rejected_case_insensitively(self):
        User.objects.create_adult(
            email="admin.one@example.com",
            alias="admin.test",
            password=self.PASSWORD,
        )

        form = AdminAdultCreationForm(
            data={
                "email": "admin.two@example.com",
                "alias": "ADMIN.TEST",
                "password1": self.PASSWORD,
                "password2": self.PASSWORD,
            }
        )

        self.assertFalse(form.is_valid())
        self.assertIn("alias", form.errors)


class AccountsAdminConfigurationTests(TestCase):
    def setUp(self):
        self.request = RequestFactory().get("/admin/")

        self.user_admin = admin.site._registry[User]
        self.profile_admin = admin.site._registry[ChildProfile]
        self.credential_admin = admin.site._registry[ChildCredential]

    def test_accounts_models_are_registered(self):
        self.assertTrue(admin.site.is_registered(User))
        self.assertTrue(admin.site.is_registered(ChildProfile))
        self.assertTrue(admin.site.is_registered(ChildCredential))

    def test_user_type_is_readonly_and_user_cannot_be_deleted(self):
        self.assertIn(
            "user_type",
            self.user_admin.readonly_fields,
        )

        self.assertFalse(
            self.user_admin.has_delete_permission(self.request)
        )

    def test_child_profile_cannot_be_added_or_deleted(self):
        self.assertFalse(
            self.profile_admin.has_add_permission(self.request)
        )
        self.assertFalse(
            self.profile_admin.has_delete_permission(self.request)
        )

    def test_child_credential_cannot_be_added_or_deleted(self):
        self.assertFalse(
            self.credential_admin.has_add_permission(self.request)
        )
        self.assertFalse(
            self.credential_admin.has_delete_permission(self.request)
        )

    def test_child_credential_admin_does_not_expose_pin_hash(self):
        self.assertNotIn(
            "pin_hash",
            self.credential_admin.fields,
        )
        self.assertNotIn(
            "pin_hash",
            self.credential_admin.readonly_fields,
        )

class AdminPasswordChangeSecurityTests(TestCase):
    ADMIN_PASSWORD = "AdminTestPassword123!"
    ADULT_PASSWORD = "AdultPassword-8472!"
    NEW_PASSWORD = "NewPassword-9283!"

    def setUp(self):
        self.superuser = User.objects.create_superuser(
            email="superadmin@example.com",
            alias="superadmin",
            password=self.ADMIN_PASSWORD,
        )

        self.child = User.objects.create_child(
            alias="admin.child",
        )

        self.adult = User.objects.create_adult(
            email="adult.admin@example.com",
            alias="admin.adult",
            password=self.ADULT_PASSWORD,
        )

        self.client.force_login(self.superuser)

    def test_child_standard_password_change_is_forbidden(self):
        response = self.client.post(
            reverse(
                "admin:auth_user_password_change",
                args=[self.child.pk],
            ),
            {
                "password1": self.NEW_PASSWORD,
                "password2": self.NEW_PASSWORD,
            },
        )

        self.assertEqual(
            response.status_code,
            403,
        )

        self.child.refresh_from_db()

        self.assertFalse(
            self.child.has_usable_password()
        )

    def test_adult_standard_password_change_remains_available(self):
        response = self.client.post(
            reverse(
                "admin:auth_user_password_change",
                args=[self.adult.pk],
            ),
            {
                "password1": self.NEW_PASSWORD,
                "password2": self.NEW_PASSWORD,
            },
        )

        self.assertEqual(
            response.status_code,
            302,
        )

        self.adult.refresh_from_db()

        self.assertTrue(
            self.adult.check_password(
                self.NEW_PASSWORD
            )
        )