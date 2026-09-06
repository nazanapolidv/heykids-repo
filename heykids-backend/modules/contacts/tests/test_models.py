from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models.deletion import ProtectedError
from django.test import TestCase

from modules.accounts.models import User
from modules.contacts.models import ContactPair


class ContactPairModelTests(TestCase):
    """
    Tests estructurales de ContactPair.

    La elegibilidad operacional de un CHILD (is_active, Family,
    Membership, PRIMARY, etc.) pertenece a services y no a este
    modelo histórico.
    """

    def setUp(self):
        self.child_one = User.objects.create_child(
            alias="child_one",
        )
        self.child_two = User.objects.create_child(
            alias="child_two",
        )
        self.adult = User.objects.create_adult(
            email="adult@example.com",
            alias="adult_one",
            password="SecurePassword123!",
        )

        # ContactPair exige representación canónica:
        # child_a UUID < child_b UUID.
        self.child_a, self.child_b = sorted(
            (self.child_one, self.child_two),
            key=lambda user: user.id,
        )

    def create_valid_pair(self) -> ContactPair:
        return ContactPair.objects.create(
            child_a=self.child_a,
            child_b=self.child_b,
        )

    def test_mod_001_allows_two_distinct_children_in_canonical_order(self):
        pair = ContactPair(
            child_a=self.child_a,
            child_b=self.child_b,
        )

        pair.full_clean()
        pair.save()

        self.assertTrue(
            ContactPair.objects.filter(
                pk=pair.pk,
                child_a=self.child_a,
                child_b=self.child_b,
            ).exists()
        )

    def test_mod_002_string_representation_contains_both_children(self):
        pair = self.create_valid_pair()

        self.assertEqual(
            str(pair),
            f"{self.child_a} ↔ {self.child_b}",
        )

    def test_mod_003_rejects_adult_as_child_a(self):
        pair = ContactPair(
            child_a=self.adult,
            child_b=self.child_b,
        )

        with self.assertRaises(ValidationError) as context:
            pair.full_clean()

        self.assertIn(
            "child_a",
            context.exception.message_dict,
        )

    def test_mod_004_rejects_adult_as_child_b(self):
        pair = ContactPair(
            child_a=self.child_a,
            child_b=self.adult,
        )

        with self.assertRaises(ValidationError) as context:
            pair.full_clean()

        self.assertIn(
            "child_b",
            context.exception.message_dict,
        )

    def test_mod_005_rejects_same_child_on_both_sides(self):
        pair = ContactPair(
            child_a=self.child_a,
            child_b=self.child_a,
        )

        with self.assertRaises(ValidationError):
            pair.full_clean()

    def test_mod_006_database_rejects_non_canonical_order(self):
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                ContactPair.objects.create(
                    child_a=self.child_b,
                    child_b=self.child_a,
                )

    def test_mod_007_database_rejects_duplicate_pair(self):
        self.create_valid_pair()

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                ContactPair.objects.create(
                    child_a=self.child_a,
                    child_b=self.child_b,
                )

    def test_mod_008_child_a_is_protected_from_deletion(self):
        self.create_valid_pair()

        with self.assertRaises(ProtectedError):
            self.child_a.delete()

    def test_mod_009_child_b_is_protected_from_deletion(self):
        self.create_valid_pair()

        with self.assertRaises(ProtectedError):
            self.child_b.delete()

    def test_mod_010_inactive_child_does_not_invalidate_historical_pair(self):
        self.child_a.is_active = False
        self.child_a.save(
            update_fields=["is_active"],
        )

        pair = ContactPair(
            child_a=self.child_a,
            child_b=self.child_b,
        )

        pair.full_clean()
        pair.save()

        self.assertTrue(
            ContactPair.objects.filter(
                pk=pair.pk,
            ).exists()
        )
