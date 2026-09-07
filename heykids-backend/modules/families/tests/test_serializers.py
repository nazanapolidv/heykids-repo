from datetime import date, timedelta

import uuid

from django.test import TestCase
from django.utils import timezone

from rest_framework import serializers

from modules.accounts.models import UserType
from modules.accounts.services import register_adult

from modules.families.api.serializers import (
    ChildCreateSerializer,
    ChildSerializer,
    FamilyCreateSerializer,
    FamilySerializer,
    FamilyUpdateSerializer,
    GuardianIdentitySerializer,
    GuardianInvitationCreateSerializer,
    GuardianInvitationSerializer,
    GuardianRelationshipSerializer,
    InvitationChildSerializer,
    InvitationFamilySerializer,
    TransferPrimarySerializer,
)
from modules.families.models import (
    FamilyMembership,
    FamilyStatus,
    GuardianInvitation,
    GuardianRelationship,
    GuardianRole,
    InvitationStatus,
    MembershipStatus,
    RelationshipStatus,
)
from modules.families.services import (
    create_child_in_family,
    create_family,
)


class FamilyCreateSerializerTests(TestCase):
    PASSWORD = "StrongPass-8472!x"

    def setUp(self):
        self.adult = register_adult(
            email="serializer.family.create@example.com",
            alias="serializer.family.create",
            password=self.PASSWORD,
        )

    def test_valid_payload_creates_family_and_membership(self):
        serializer = FamilyCreateSerializer(
            data={
                "name": "Familia Serializer",
            },
            context={
                "actor": self.adult,
            },
        )

        self.assertTrue(
            serializer.is_valid(),
            serializer.errors,
        )

        family = serializer.save()

        self.assertEqual(
            family.name,
            "Familia Serializer",
        )
        self.assertEqual(
            family.status,
            FamilyStatus.ACTIVE,
        )

        self.assertTrue(
            FamilyMembership.objects.filter(
                family=family,
                user=self.adult,
                status=MembershipStatus.ACTIVE,
            ).exists()
        )

    def test_name_is_trimmed(self):
        serializer = FamilyCreateSerializer(
            data={
                "name": "   Familia Trim   ",
            },
            context={
                "actor": self.adult,
            },
        )

        self.assertTrue(
            serializer.is_valid(),
            serializer.errors,
        )

        family = serializer.save()

        self.assertEqual(
            family.name,
            "Familia Trim",
        )

    def test_blank_name_is_rejected(self):
        serializer = FamilyCreateSerializer(
            data={
                "name": "   ",
            },
            context={
                "actor": self.adult,
            },
        )

        self.assertFalse(serializer.is_valid())
        self.assertIn(
            "name",
            serializer.errors,
        )

    def test_name_longer_than_100_characters_is_rejected(self):
        serializer = FamilyCreateSerializer(
            data={
                "name": "A" * 101,
            },
            context={
                "actor": self.adult,
            },
        )

        self.assertFalse(serializer.is_valid())
        self.assertIn(
            "name",
            serializer.errors,
        )


class FamilyUpdateSerializerTests(TestCase):
    PASSWORD = "StrongPass-8472!x"

    def setUp(self):
        self.adult = register_adult(
            email="serializer.family.update@example.com",
            alias="serializer.family.update",
            password=self.PASSWORD,
        )

        self.family = create_family(
            creator=self.adult,
            name="Familia Original",
        )

    def test_valid_name_updates_family(self):
        serializer = FamilyUpdateSerializer(
            self.family,
            data={
                "name": "Familia Actualizada",
            },
            partial=True,
            context={
                "actor": self.adult,
            },
        )

        self.assertTrue(
            serializer.is_valid(),
            serializer.errors,
        )

        family = serializer.save()

        self.assertEqual(
            family.name,
            "Familia Actualizada",
        )

    def test_empty_patch_is_rejected(self):
        serializer = FamilyUpdateSerializer(
            self.family,
            data={},
            partial=True,
            context={
                "actor": self.adult,
            },
        )

        self.assertFalse(serializer.is_valid())
        self.assertIn(
            "name",
            serializer.errors,
        )

    def test_blank_name_is_rejected(self):
        serializer = FamilyUpdateSerializer(
            self.family,
            data={
                "name": "   ",
            },
            partial=True,
            context={
                "actor": self.adult,
            },
        )

        self.assertFalse(serializer.is_valid())
        self.assertIn(
            "name",
            serializer.errors,
        )


class FamilyRepresentationSerializerTests(TestCase):
    PASSWORD = "StrongPass-8472!x"

    def test_representation_exposes_only_public_family_fields(self):
        adult = register_adult(
            email="serializer.family.output@example.com",
            alias="serializer.family.output",
            password=self.PASSWORD,
        )

        family = create_family(
            creator=adult,
            name="Familia Output",
        )

        data = FamilySerializer(family).data

        self.assertEqual(
            set(data.keys()),
            {
                "id",
                "name",
                "status",
                "created_at",
                "updated_at",
                "archived_at",
            },
        )

        self.assertNotIn(
            "created_by",
            data,
        )
        self.assertNotIn(
            "archived_by",
            data,
        )

class ChildCreateSerializerTests(TestCase):
    PASSWORD = "StrongPass-8472!x"
    PIN = "482731"

    def setUp(self):
        self.adult = register_adult(
            email="serializer.child.create@example.com",
            alias="serializer.child.create",
            password=self.PASSWORD,
        )

        self.family = create_family(
            creator=self.adult,
            name="Familia Child Serializer",
        )

    def _serializer(self, data):
        return ChildCreateSerializer(
            data=data,
            context={
                "family": self.family,
                "actor": self.adult,
            },
        )

    def test_valid_payload_creates_complete_child_structure(self):
        serializer = self._serializer(
            {
                "alias": "serializer.child",
                "birth_date": date(2015, 6, 15),
                "pin": self.PIN,
            }
        )

        self.assertTrue(
            serializer.is_valid(),
            serializer.errors,
        )

        child = serializer.save()

        self.assertEqual(
            child.user_type,
            UserType.CHILD,
        )
        self.assertEqual(
            child.alias,
            "serializer.child",
        )
        self.assertEqual(
            child.child_profile.birth_date,
            date(2015, 6, 15),
        )

        self.assertTrue(
            FamilyMembership.objects.filter(
                family=self.family,
                user=child,
                status=MembershipStatus.ACTIVE,
            ).exists()
        )

        relationship = GuardianRelationship.objects.get(
            family=self.family,
            guardian=self.adult,
            child=child,
        )

        self.assertEqual(
            relationship.role,
            GuardianRole.PRIMARY,
        )
        self.assertEqual(
            relationship.status,
            RelationshipStatus.ACTIVE,
        )

    def test_blank_alias_is_rejected(self):
        serializer = self._serializer(
            {
                "alias": "   ",
                "birth_date": date(2015, 6, 15),
                "pin": self.PIN,
            }
        )

        self.assertFalse(serializer.is_valid())
        self.assertIn(
            "alias",
            serializer.errors,
        )

    def test_alias_longer_than_30_characters_is_rejected(self):
        serializer = self._serializer(
            {
                "alias": "a" * 31,
                "birth_date": date(2015, 6, 15),
                "pin": self.PIN,
            }
        )

        self.assertFalse(serializer.is_valid())
        self.assertIn(
            "alias",
            serializer.errors,
        )

    def test_invalid_pin_is_translated_to_serializer_validation_error(self):
        serializer = self._serializer(
            {
                "alias": "serializer.bad.pin",
                "birth_date": date(2015, 6, 15),
                "pin": "111111",
            }
        )

        self.assertTrue(
            serializer.is_valid(),
            serializer.errors,
        )

        with self.assertRaises(
            serializers.ValidationError
        ):
            serializer.save()

    def test_future_birth_date_is_translated_to_serializer_validation_error(
        self,
    ):
        serializer = self._serializer(
            {
                "alias": "serializer.future.birth",
                "birth_date": date.today() + timedelta(days=1),
                "pin": self.PIN,
            }
        )

        self.assertTrue(
            serializer.is_valid(),
            serializer.errors,
        )

        with self.assertRaises(
            serializers.ValidationError
        ):
            serializer.save()


class ChildRepresentationSerializerTests(TestCase):
    PASSWORD = "StrongPass-8472!x"
    PIN = "482731"

    def test_child_representation_exposes_only_safe_fields(self):
        adult = register_adult(
            email="serializer.child.output@example.com",
            alias="serializer.child.output",
            password=self.PASSWORD,
        )

        family = create_family(
            creator=adult,
            name="Familia Child Output",
        )

        serializer = ChildCreateSerializer(
            data={
                "alias": "serializer.output.child",
                "birth_date": date(2015, 6, 15),
                "pin": self.PIN,
            },
            context={
                "family": family,
                "actor": adult,
            },
        )

        self.assertTrue(
            serializer.is_valid(),
            serializer.errors,
        )

        child = serializer.save()

        data = ChildSerializer(child).data

        self.assertEqual(
            set(data.keys()),
            {
                "id",
                "alias",
                "user_type",
                "birth_date",
            },
        )

        self.assertEqual(
            data["user_type"],
            UserType.CHILD,
        )
        self.assertEqual(
            data["birth_date"],
            "2015-06-15",
        )

        self.assertNotIn("pin", data)
        self.assertNotIn("pin_hash", data)
        self.assertNotIn("child_credential", data)
        self.assertNotIn("failed_attempts", data)
        self.assertNotIn("locked_until", data)
        self.assertNotIn("email", data)

class GuardianSerializerTests(TestCase):
    PASSWORD = "StrongPass-8472!x"
    PIN = "482731"

    def setUp(self):
        self.primary = register_adult(
            email="serializer.guardian.primary@example.com",
            alias="serializer.guardian.primary",
            password=self.PASSWORD,
        )

        self.family = create_family(
            creator=self.primary,
            name="Familia Guardian Serializer",
        )

        self.child = create_child_in_family(
            family=self.family,
            actor=self.primary,
            alias="serializer.guardian.child",
            birth_date=date(2015, 6, 15),
            pin=self.PIN,
        )

        self.relationship = GuardianRelationship.objects.get(
            family=self.family,
            guardian=self.primary,
            child=self.child,
        )

    def test_guardian_identity_exposes_only_id_and_alias(self):
        data = GuardianIdentitySerializer(
            self.primary
        ).data

        self.assertEqual(
            set(data.keys()),
            {
                "id",
                "alias",
            },
        )

        self.assertNotIn("email", data)
        self.assertNotIn("user_type", data)
        self.assertNotIn("password", data)

    def test_guardian_relationship_exposes_safe_contextual_fields(self):
        data = GuardianRelationshipSerializer(
            self.relationship
        ).data

        self.assertEqual(
            set(data.keys()),
            {
                "id",
                "guardian",
                "role",
                "status",
                "created_at",
            },
        )

        self.assertEqual(
            data["guardian"]["id"],
            str(self.primary.id),
        )

        self.assertEqual(
            data["guardian"]["alias"],
            self.primary.alias,
        )

        self.assertEqual(
            data["role"],
            GuardianRole.PRIMARY,
        )

        self.assertNotIn(
            "email",
            data["guardian"],
        )

        self.assertNotIn(
            "created_by",
            data,
        )

        self.assertNotIn(
            "revoked_by",
            data,
        )

        self.assertNotIn(
            "revoked_at",
            data,
        )


class TransferPrimarySerializerTests(TestCase):
    def test_valid_relationship_uuid_is_accepted(self):
        relationship_id = uuid.uuid4()

        serializer = TransferPrimarySerializer(
            data={
                "relationship_id": str(
                    relationship_id
                ),
            }
        )

        self.assertTrue(
            serializer.is_valid(),
            serializer.errors,
        )

        self.assertEqual(
            serializer.validated_data[
                "relationship_id"
            ],
            relationship_id,
        )

    def test_invalid_relationship_uuid_is_rejected(self):
        serializer = TransferPrimarySerializer(
            data={
                "relationship_id": "not-a-uuid",
            }
        )

        self.assertFalse(
            serializer.is_valid()
        )

        self.assertIn(
            "relationship_id",
            serializer.errors,
        )

class GuardianInvitationSerializerTests(TestCase):
    PASSWORD = "StrongPass-8472!x"
    PIN = "482731"

    def setUp(self):
        self.primary = register_adult(
            email="serializer.invitation.primary@example.com",
            alias="serializer.invitation.primary",
            password=self.PASSWORD,
        )

        self.invitee = register_adult(
            email="serializer.invitation.invitee@example.com",
            alias="serializer.invitation.invitee",
            password=self.PASSWORD,
        )

        self.family = create_family(
            creator=self.primary,
            name="Familia Invitation Serializer",
        )

        self.child = create_child_in_family(
            family=self.family,
            actor=self.primary,
            alias="serializer.invitation.child",
            birth_date=date(2015, 6, 15),
            pin=self.PIN,
        )

    def _create_serializer(self, data):
        return GuardianInvitationCreateSerializer(
            data=data,
            context={
                "family": self.family,
                "child": self.child,
                "actor": self.primary,
            },
        )

    def test_valid_payload_creates_pending_invitation(self):
        before = timezone.now()

        serializer = self._create_serializer(
            {
                "invitee_email": self.invitee.email,
            }
        )

        self.assertTrue(
            serializer.is_valid(),
            serializer.errors,
        )

        invitation = serializer.save()

        after = timezone.now()

        self.assertEqual(
            invitation.family,
            self.family,
        )
        self.assertEqual(
            invitation.child,
            self.child,
        )
        self.assertEqual(
            invitation.invited_by,
            self.primary,
        )
        self.assertEqual(
            invitation.invitee,
            self.invitee,
        )
        self.assertEqual(
            invitation.status,
            InvitationStatus.PENDING,
        )
        self.assertIsNone(
            invitation.resolved_at,
        )

        self.assertGreaterEqual(
            invitation.expires_at,
            before + timedelta(days=7),
        )
        self.assertLessEqual(
            invitation.expires_at,
            after + timedelta(days=7),
        )

    def test_invitee_email_is_normalized_by_domain(self):
        serializer = self._create_serializer(
            {
                "invitee_email": (
                    "SERIALIZER.INVITATION.INVITEE@EXAMPLE.COM"
                ),
            }
        )

        self.assertTrue(
            serializer.is_valid(),
            serializer.errors,
        )

        invitation = serializer.save()

        self.assertEqual(
            invitation.invitee,
            self.invitee,
        )

    def test_invalid_email_format_is_rejected(self):
        serializer = self._create_serializer(
            {
                "invitee_email": "not-an-email",
            }
        )

        self.assertFalse(
            serializer.is_valid()
        )

        self.assertIn(
            "invitee_email",
            serializer.errors,
        )

    def test_invitation_representation_exposes_only_safe_fields(self):
        serializer = self._create_serializer(
            {
                "invitee_email": self.invitee.email,
            }
        )

        self.assertTrue(
            serializer.is_valid(),
            serializer.errors,
        )

        invitation = serializer.save()

        data = GuardianInvitationSerializer(
            invitation
        ).data

        self.assertEqual(
            set(data.keys()),
            {
                "id",
                "family",
                "child",
                "invited_by",
                "invitee",
                "status",
                "created_at",
                "expires_at",
                "resolved_at",
            },
        )

        self.assertEqual(
            set(data["family"].keys()),
            {
                "id",
                "name",
            },
        )

        self.assertEqual(
            set(data["child"].keys()),
            {
                "id",
                "alias",
            },
        )

        self.assertEqual(
            set(data["invited_by"].keys()),
            {
                "id",
                "alias",
            },
        )

        self.assertEqual(
            set(data["invitee"].keys()),
            {
                "id",
                "alias",
            },
        )

        self.assertNotIn(
            "email",
            data["invited_by"],
        )
        self.assertNotIn(
            "email",
            data["invitee"],
        )
        self.assertNotIn(
            "invitee_email",
            data,
        )

    def test_pending_invitation_representation_has_null_resolved_at(self):
        serializer = self._create_serializer(
            {
                "invitee_email": self.invitee.email,
            }
        )

        self.assertTrue(
            serializer.is_valid(),
            serializer.errors,
        )

        invitation = serializer.save()

        data = GuardianInvitationSerializer(
            invitation
        ).data

        self.assertEqual(
            data["status"],
            InvitationStatus.PENDING,
        )
        self.assertIsNone(
            data["resolved_at"],
        )