import uuid
from datetime import date, timedelta

from django.urls import reverse
from django.utils import timezone

from rest_framework import status
from rest_framework.test import APITestCase

from modules.accounts.services import (
    register_adult,
    register_child,
)
from modules.accounts.tokens import issue_auth_tokens
from modules.families.models import (
    Family,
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
    archive_family,
    create_child_in_family,
    create_family,
)


class FamilyAPITests(APITestCase):
    PASSWORD = "StrongPass-8472!x"
    PIN = "482731"

    def setUp(self):
        self.adult = register_adult(
            email="family.api.adult@example.com",
            alias="family.api.adult",
            password=self.PASSWORD,
        )

        self.outsider = register_adult(
            email="family.api.outsider@example.com",
            alias="family.api.outsider",
            password=self.PASSWORD,
        )

        self.family = create_family(
            creator=self.adult,
            name="Familia API",
        )

        self.outsider_family = create_family(
            creator=self.outsider,
            name="Familia Externa",
        )

        self.list_url = reverse(
            "families:family-list-create"
        )

    def _authenticate(self, user):
        tokens = issue_auth_tokens(
            user=user,
        )

        self.client.credentials(
            HTTP_AUTHORIZATION=f"Bearer {tokens.access}"
        )

    def _detail_url(self, family):
        return reverse(
            "families:family-detail",
            kwargs={
                "family_id": family.id,
            },
        )

    def _archive_url(self, family):
        return reverse(
            "families:family-archive",
            kwargs={
                "family_id": family.id,
            },
        )

    def _leave_url(self, family):
        return reverse(
            "families:family-leave",
            kwargs={
                "family_id": family.id,
            },
        )

    def test_without_access_token_returns_401(self):
        response = self.client.get(
            self.list_url,
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_401_UNAUTHORIZED,
        )

    def test_child_access_token_returns_403(self):
        child = register_child(
            alias="family.api.child",
            birth_date=date(2015, 6, 15),
            pin=self.PIN,
        )

        self._authenticate(child)

        response = self.client.get(
            self.list_url,
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_403_FORBIDDEN,
        )

    def test_adult_can_create_family(self):
        self._authenticate(self.adult)

        response = self.client.post(
            self.list_url,
            {
                "name": "   Nueva Familia   ",
            },
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_201_CREATED,
        )

        family = Family.objects.get(
            pk=response.data["id"],
        )

        self.assertEqual(
            family.name,
            "Nueva Familia",
        )
        self.assertEqual(
            family.status,
            FamilyStatus.ACTIVE,
        )
        self.assertEqual(
            family.created_by,
            self.adult,
        )

        self.assertTrue(
            FamilyMembership.objects.filter(
                family=family,
                user=self.adult,
                status=MembershipStatus.ACTIVE,
            ).exists()
        )

    def test_create_does_not_mass_assign_sensitive_fields(self):
        self._authenticate(self.adult)

        response = self.client.post(
            self.list_url,
            {
                "name": "Familia Protegida",
                "status": FamilyStatus.ARCHIVED,
                "created_by": str(self.outsider.id),
            },
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_201_CREATED,
        )

        family = Family.objects.get(
            pk=response.data["id"],
        )

        self.assertEqual(
            family.status,
            FamilyStatus.ACTIVE,
        )
        self.assertEqual(
            family.created_by,
            self.adult,
        )

        self.assertFalse(
            FamilyMembership.objects.filter(
                family=family,
                user=self.outsider,
                status=MembershipStatus.ACTIVE,
            ).exists()
        )

    def test_list_returns_only_active_families_for_member(self):
        archived_family = create_family(
            creator=self.adult,
            name="Familia Archivada",
        )

        archived_family.status = FamilyStatus.ARCHIVED
        archived_family.archived_by = self.adult
        archived_family.archived_at = timezone.now()
        archived_family.save(
            update_fields=[
                "status",
                "archived_by",
                "archived_at",
                "updated_at",
            ]
        )

        self._authenticate(self.adult)

        response = self.client.get(
            self.list_url,
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_200_OK,
        )

        returned_ids = {
            item["id"]
            for item in response.data
        }

        self.assertEqual(
            returned_ids,
            {
                str(self.family.id),
            },
        )

        self.assertNotIn(
            str(self.outsider_family.id),
            returned_ids,
        )

        self.assertNotIn(
            str(archived_family.id),
            returned_ids,
        )

    def test_detail_returns_own_family(self):
        self._authenticate(self.adult)

        response = self.client.get(
            self._detail_url(self.family),
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_200_OK,
        )

        self.assertEqual(
            response.data["id"],
            str(self.family.id),
        )

        self.assertEqual(
            response.data["name"],
            self.family.name,
        )

    def test_detail_outside_scope_returns_404(self):
        self._authenticate(self.adult)

        response = self.client.get(
            self._detail_url(
                self.outsider_family
            ),
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_404_NOT_FOUND,
        )

    def test_nonexistent_detail_returns_404(self):
        self._authenticate(self.adult)

        url = reverse(
            "families:family-detail",
            kwargs={
                "family_id": uuid.uuid4(),
            },
        )

        response = self.client.get(url)

        self.assertEqual(
            response.status_code,
            status.HTTP_404_NOT_FOUND,
        )

    def test_archived_family_detail_remains_available(self):
        self.family.status = FamilyStatus.ARCHIVED
        self.family.archived_by = self.adult
        self.family.archived_at = timezone.now()
        self.family.save(
            update_fields=[
                "status",
                "archived_by",
                "archived_at",
                "updated_at",
            ]
        )

        self._authenticate(self.adult)

        response = self.client.get(
            self._detail_url(self.family),
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_200_OK,
        )

        self.assertEqual(
            response.data["status"],
            FamilyStatus.ARCHIVED,
        )

    def test_adult_can_update_family_name(self):
        self._authenticate(self.adult)

        response = self.client.patch(
            self._detail_url(self.family),
            {
                "name": "Familia Actualizada",
            },
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_200_OK,
        )

        self.family.refresh_from_db()

        self.assertEqual(
            self.family.name,
            "Familia Actualizada",
        )

    def test_empty_patch_returns_400(self):
        self._authenticate(self.adult)

        response = self.client.patch(
            self._detail_url(self.family),
            {},
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_400_BAD_REQUEST,
        )

        self.assertIn(
            "name",
            response.data,
        )

    def test_patch_archived_family_returns_409(self):
        self.family.status = FamilyStatus.ARCHIVED
        self.family.archived_by = self.adult
        self.family.archived_at = timezone.now()
        self.family.save(
            update_fields=[
                "status",
                "archived_by",
                "archived_at",
                "updated_at",
            ]
        )

        self._authenticate(self.adult)

        response = self.client.patch(
            self._detail_url(self.family),
            {
                "name": "No debería cambiar",
            },
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_409_CONFLICT,
        )

        self.family.refresh_from_db()

        self.assertEqual(
            self.family.name,
            "Familia API",
        )
    def test_adult_can_archive_empty_family(self):
        self._authenticate(self.adult)

        response = self.client.post(
            self._archive_url(self.family),
            {},
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_200_OK,
        )

        self.family.refresh_from_db()

        self.assertEqual(
            self.family.status,
            FamilyStatus.ARCHIVED,
        )
        self.assertEqual(
            self.family.archived_by,
            self.adult,
        )
        self.assertIsNotNone(
            self.family.archived_at,
        )

        self.assertEqual(
            response.data["status"],
            FamilyStatus.ARCHIVED,
        )


    def test_archive_family_with_active_child_returns_409(self):
        create_child_in_family(
            family=self.family,
            actor=self.adult,
            alias="family.api.archive.child",
            birth_date=date(2015, 6, 15),
            pin=self.PIN,
        )

        self._authenticate(self.adult)

        response = self.client.post(
            self._archive_url(self.family),
            {},
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_409_CONFLICT,
        )

        self.family.refresh_from_db()

        self.assertEqual(
            self.family.status,
            FamilyStatus.ACTIVE,
        )


    def test_archive_family_with_pending_invitation_returns_409(self):
        child = register_child(
            alias="family.api.pending.child",
            birth_date=date(2015, 6, 15),
            pin=self.PIN,
        )

        GuardianInvitation.objects.create(
            family=self.family,
            child=child,
            invited_by=self.adult,
            invitee=self.outsider,
            status=InvitationStatus.PENDING,
            expires_at=timezone.now() + timedelta(days=1),
        )

        self._authenticate(self.adult)

        response = self.client.post(
            self._archive_url(self.family),
            {},
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_409_CONFLICT,
        )

        self.family.refresh_from_db()

        self.assertEqual(
            self.family.status,
            FamilyStatus.ACTIVE,
        )


    def test_archive_expires_old_pending_invitation_and_succeeds(self):
        child = register_child(
            alias="family.api.expired.child",
            birth_date=date(2015, 6, 15),
            pin=self.PIN,
        )

        invitation = GuardianInvitation.objects.create(
            family=self.family,
            child=child,
            invited_by=self.adult,
            invitee=self.outsider,
            status=InvitationStatus.PENDING,
            expires_at=timezone.now() - timedelta(seconds=1),
        )

        self._authenticate(self.adult)

        response = self.client.post(
            self._archive_url(self.family),
            {},
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_200_OK,
        )

        invitation.refresh_from_db()
        self.family.refresh_from_db()

        self.assertEqual(
            invitation.status,
            InvitationStatus.EXPIRED,
        )
        self.assertIsNotNone(
            invitation.resolved_at,
        )

        self.assertEqual(
            self.family.status,
            FamilyStatus.ARCHIVED,
        )


    def test_archive_outside_scope_returns_404(self):
        self._authenticate(self.adult)

        response = self.client.post(
            self._archive_url(self.outsider_family),
            {},
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_404_NOT_FOUND,
        )


    def test_archiving_already_archived_family_returns_409(self):
        self.family.status = FamilyStatus.ARCHIVED
        self.family.archived_by = self.adult
        self.family.archived_at = timezone.now()
        self.family.save(
            update_fields=[
                "status",
                "archived_by",
                "archived_at",
                "updated_at",
            ]
        )

        self._authenticate(self.adult)

        response = self.client.post(
            self._archive_url(self.family),
            {},
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_409_CONFLICT,
        )


    def test_adult_can_leave_family_when_another_adult_remains(self):
        remaining_adult = register_adult(
            email="family.api.remaining@example.com",
            alias="family.api.remaining",
            password=self.PASSWORD,
        )

        FamilyMembership.objects.create(
            family=self.family,
            user=remaining_adult,
            status=MembershipStatus.ACTIVE,
        )

        self._authenticate(self.adult)

        response = self.client.post(
            self._leave_url(self.family),
            {},
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_204_NO_CONTENT,
        )

        membership = FamilyMembership.objects.get(
            family=self.family,
            user=self.adult,
        )

        self.assertEqual(
            membership.status,
            MembershipStatus.REMOVED,
        )

        self.assertTrue(
            FamilyMembership.objects.filter(
                family=self.family,
                user=remaining_adult,
                status=MembershipStatus.ACTIVE,
            ).exists()
        )


    def test_last_active_adult_cannot_leave_family(self):
        self._authenticate(self.adult)

        response = self.client.post(
            self._leave_url(self.family),
            {},
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_409_CONFLICT,
        )

        self.assertTrue(
            FamilyMembership.objects.filter(
                family=self.family,
                user=self.adult,
                status=MembershipStatus.ACTIVE,
            ).exists()
        )


    def test_primary_guardian_cannot_leave_family(self):
        child = create_child_in_family(
            family=self.family,
            actor=self.adult,
            alias="family.api.primary.child",
            birth_date=date(2015, 6, 15),
            pin=self.PIN,
        )

        other_adult = register_adult(
            email="family.api.primary.other@example.com",
            alias="family.api.primary.other",
            password=self.PASSWORD,
        )

        FamilyMembership.objects.create(
            family=self.family,
            user=other_adult,
            status=MembershipStatus.ACTIVE,
        )

        self._authenticate(self.adult)

        response = self.client.post(
            self._leave_url(self.family),
            {},
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_409_CONFLICT,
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


    def test_leaving_family_revokes_secondary_relationships(self):
        child = create_child_in_family(
            family=self.family,
            actor=self.adult,
            alias="family.api.leave.child",
            birth_date=date(2015, 6, 15),
            pin=self.PIN,
        )

        secondary = register_adult(
            email="family.api.secondary.leave@example.com",
            alias="family.api.secondary.leave",
            password=self.PASSWORD,
        )

        membership = FamilyMembership.objects.create(
            family=self.family,
            user=secondary,
            status=MembershipStatus.ACTIVE,
        )

        relationship = GuardianRelationship.objects.create(
            family=self.family,
            guardian=secondary,
            child=child,
            role=GuardianRole.SECONDARY,
            status=RelationshipStatus.ACTIVE,
            created_by=self.adult,
        )

        _add_continuity_replacement(
            family=self.family, child=child, creator=self.adult,
            label="api_leave",
        )

        self._authenticate(secondary)

        response = self.client.post(
            self._leave_url(self.family),
            {},
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_204_NO_CONTENT,
        )

        membership.refresh_from_db()
        relationship.refresh_from_db()

        self.assertEqual(
            membership.status,
            MembershipStatus.REMOVED,
        )

        self.assertEqual(
            relationship.status,
            RelationshipStatus.REVOKED,
        )
        self.assertEqual(
            relationship.revoked_by,
            secondary,
        )
        self.assertIsNotNone(
            relationship.revoked_at,
        )


    def test_leave_outside_scope_returns_404(self):
        self._authenticate(self.adult)

        response = self.client.post(
            self._leave_url(self.outsider_family),
            {},
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_404_NOT_FOUND,
        )


    def test_leave_archived_family_returns_409(self):
        self.family.status = FamilyStatus.ARCHIVED
        self.family.archived_by = self.adult
        self.family.archived_at = timezone.now()
        self.family.save(
            update_fields=[
                "status",
                "archived_by",
                "archived_at",
                "updated_at",
            ]
        )

        self._authenticate(self.adult)

        response = self.client.post(
            self._leave_url(self.family),
            {},
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_409_CONFLICT,
        )

class FamilyChildrenAPITests(APITestCase):
    PASSWORD = "StrongPass-8472!x"
    PIN = "482731"

    def setUp(self):
        self.primary = register_adult(
            email="children.api.primary@example.com",
            alias="children.api.primary",
            password=self.PASSWORD,
        )

        self.member = register_adult(
            email="children.api.member@example.com",
            alias="children.api.member",
            password=self.PASSWORD,
        )

        self.outsider = register_adult(
            email="children.api.outsider@example.com",
            alias="children.api.outsider",
            password=self.PASSWORD,
        )

        self.family = create_family(
            creator=self.primary,
            name="Familia Children API",
        )

        self.child = create_child_in_family(
            family=self.family,
            actor=self.primary,
            alias="children.api.child",
            birth_date=date(2015, 6, 15),
            pin=self.PIN,
        )

        FamilyMembership.objects.create(
            family=self.family,
            user=self.member,
            status=MembershipStatus.ACTIVE,
        )

        self.outsider_family = create_family(
            creator=self.outsider,
            name="Familia Children Externa",
        )

        self.url = reverse(
            "families:family-children",
            kwargs={
                "family_id": self.family.id,
            },
        )

    def _authenticate(self, user):
        tokens = issue_auth_tokens(
            user=user,
        )

        self.client.credentials(
            HTTP_AUTHORIZATION=f"Bearer {tokens.access}"
        )

    def test_without_access_token_returns_401(self):
        response = self.client.get(
            self.url,
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_401_UNAUTHORIZED,
        )

    def test_child_access_token_returns_403(self):
        self._authenticate(self.child)

        response = self.client.get(
            self.url,
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_403_FORBIDDEN,
        )

    def test_primary_can_list_child(self):
        self._authenticate(self.primary)

        response = self.client.get(
            self.url,
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_200_OK,
        )

        self.assertEqual(
            len(response.data),
            1,
        )

        self.assertEqual(
            response.data[0]["id"],
            str(self.child.id),
        )

        self.assertEqual(
            response.data[0]["alias"],
            self.child.alias,
        )

        self.assertEqual(
            response.data[0]["birth_date"],
            "2015-06-15",
        )

    def test_child_list_does_not_expose_credentials(self):
        self._authenticate(self.primary)

        response = self.client.get(
            self.url,
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_200_OK,
        )

        data = response.data[0]

        self.assertEqual(
            set(data.keys()),
            {
                "id",
                "alias",
                "user_type",
                "birth_date",
            },
        )

        self.assertNotIn("pin", data)
        self.assertNotIn("pin_hash", data)
        self.assertNotIn("child_credential", data)
        self.assertNotIn("failed_attempts", data)
        self.assertNotIn("locked_until", data)
        self.assertNotIn("email", data)

    def test_family_membership_alone_does_not_grant_child_visibility(self):
        self._authenticate(self.member)

        response = self.client.get(
            self.url,
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_200_OK,
        )

        self.assertEqual(
            response.data,
            [],
        )

    def test_secondary_guardian_can_list_child(self):
        GuardianRelationship.objects.create(
            family=self.family,
            guardian=self.member,
            child=self.child,
            role=GuardianRole.SECONDARY,
            status=RelationshipStatus.ACTIVE,
            created_by=self.primary,
        )

        self._authenticate(self.member)

        response = self.client.get(
            self.url,
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_200_OK,
        )

        returned_ids = {
            item["id"]
            for item in response.data
        }

        self.assertEqual(
            returned_ids,
            {
                str(self.child.id),
            },
        )

    def test_active_member_can_create_child_and_becomes_primary(self):
        self._authenticate(self.member)

        response = self.client.post(
            self.url,
            {
                "alias": "children.api.new.child",
                "birth_date": "2016-08-20",
                "pin": self.PIN,
            },
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_201_CREATED,
        )

        child_id = response.data["id"]

        membership = FamilyMembership.objects.get(
            family=self.family,
            user_id=child_id,
        )

        self.assertEqual(
            membership.status,
            MembershipStatus.ACTIVE,
        )

        relationship = GuardianRelationship.objects.get(
            family=self.family,
            guardian=self.member,
            child_id=child_id,
        )

        self.assertEqual(
            relationship.role,
            GuardianRole.PRIMARY,
        )
        self.assertEqual(
            relationship.status,
            RelationshipStatus.ACTIVE,
        )

    def test_create_child_response_never_returns_pin_or_credentials(self):
        self._authenticate(self.member)

        response = self.client.post(
            self.url,
            {
                "alias": "children.api.safe.child",
                "birth_date": "2016-08-20",
                "pin": self.PIN,
            },
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_201_CREATED,
        )

        self.assertEqual(
            set(response.data.keys()),
            {
                "id",
                "alias",
                "user_type",
                "birth_date",
            },
        )

        self.assertNotIn("pin", response.data)
        self.assertNotIn("pin_hash", response.data)
        self.assertNotIn("email", response.data)

    def test_invalid_pin_returns_400_and_does_not_create_child(self):
        self._authenticate(self.member)

        response = self.client.post(
            self.url,
            {
                "alias": "children.api.bad.pin",
                "birth_date": "2016-08-20",
                "pin": "111111",
            },
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_400_BAD_REQUEST,
        )

        self.assertFalse(
            FamilyMembership.objects.filter(
                family=self.family,
                user__alias="children.api.bad.pin",
            ).exists()
        )

    def test_future_birth_date_returns_400_and_does_not_create_child(self):
        self._authenticate(self.member)

        future_date = (
            date.today() + timedelta(days=1)
        ).isoformat()

        response = self.client.post(
            self.url,
            {
                "alias": "children.api.future.child",
                "birth_date": future_date,
                "pin": self.PIN,
            },
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_400_BAD_REQUEST,
        )

        self.assertFalse(
            FamilyMembership.objects.filter(
                family=self.family,
                user__alias="children.api.future.child",
            ).exists()
        )

    def test_family_outside_scope_returns_404(self):
        self._authenticate(self.primary)

        url = reverse(
            "families:family-children",
            kwargs={
                "family_id": self.outsider_family.id,
            },
        )

        response = self.client.get(
            url,
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_404_NOT_FOUND,
        )

    def test_cannot_create_child_in_archived_family(self):
        archived_family = create_family(
            creator=self.member,
            name="Familia Archived Children",
        )

        archive_family(
            family=archived_family,
            actor=self.member,
        )

        url = reverse(
            "families:family-children",
            kwargs={
                "family_id": archived_family.id,
            },
        )

        self._authenticate(self.member)

        response = self.client.post(
            url,
            {
                "alias": "children.api.archived.child",
                "birth_date": "2016-08-20",
                "pin": self.PIN,
            },
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_409_CONFLICT,
        )

        self.assertFalse(
            FamilyMembership.objects.filter(
                family=archived_family,
                user__alias="children.api.archived.child",
            ).exists()
        )

class GuardianAPITests(APITestCase):
    PASSWORD = "StrongPass-8472!x"
    PIN = "482731"

    def setUp(self):
        self.primary = register_adult(
            email="guardian.api.primary@example.com",
            alias="guardian.api.primary",
            password=self.PASSWORD,
        )

        self.secondary = register_adult(
            email="guardian.api.secondary@example.com",
            alias="guardian.api.secondary",
            password=self.PASSWORD,
        )

        self.member = register_adult(
            email="guardian.api.member@example.com",
            alias="guardian.api.member",
            password=self.PASSWORD,
        )

        self.family = create_family(
            creator=self.primary,
            name="Familia Guardian API",
        )

        self.child = create_child_in_family(
            family=self.family,
            actor=self.primary,
            alias="guardian.api.child",
            birth_date=date(2015, 6, 15),
            pin=self.PIN,
        )

        FamilyMembership.objects.create(
            family=self.family,
            user=self.secondary,
            status=MembershipStatus.ACTIVE,
        )

        self.secondary_relationship = (
            GuardianRelationship.objects.create(
                family=self.family,
                guardian=self.secondary,
                child=self.child,
                role=GuardianRole.SECONDARY,
                status=RelationshipStatus.ACTIVE,
                created_by=self.primary,
            )
        )

        FamilyMembership.objects.create(
            family=self.family,
            user=self.member,
            status=MembershipStatus.ACTIVE,
        )

        self.primary_relationship = (
            GuardianRelationship.objects.get(
                family=self.family,
                guardian=self.primary,
                child=self.child,
            )
        )

        self.guardians_url = reverse(
            "families:child-guardians",
            kwargs={
                "family_id": self.family.id,
                "child_id": self.child.id,
            },
        )

        self.revoke_url = reverse(
            "families:guardian-revoke",
            kwargs={
                "family_id": self.family.id,
                "child_id": self.child.id,
                "relationship_id": self.secondary_relationship.id,
            },
        )

        self.transfer_url = reverse(
            "families:transfer-primary",
            kwargs={
                "family_id": self.family.id,
                "child_id": self.child.id,
            },
        )

    def _authenticate(self, user):
        tokens = issue_auth_tokens(
            user=user,
        )

        self.client.credentials(
            HTTP_AUTHORIZATION=f"Bearer {tokens.access}"
        )

    def test_without_access_token_returns_401(self):
        response = self.client.get(
            self.guardians_url,
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_401_UNAUTHORIZED,
        )

    def test_child_access_token_returns_403(self):
        self._authenticate(self.child)

        response = self.client.get(
            self.guardians_url,
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_403_FORBIDDEN,
        )

    def test_primary_can_list_active_guardians(self):
        self._authenticate(self.primary)

        response = self.client.get(
            self.guardians_url,
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_200_OK,
        )

        returned_ids = {
            item["guardian"]["id"]
            for item in response.data
        }

        self.assertEqual(
            returned_ids,
            {
                str(self.primary.id),
                str(self.secondary.id),
            },
        )

    def test_secondary_can_list_active_guardians(self):
        self._authenticate(self.secondary)

        response = self.client.get(
            self.guardians_url,
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_200_OK,
        )

        returned_ids = {
            item["guardian"]["id"]
            for item in response.data
        }

        self.assertEqual(
            returned_ids,
            {
                str(self.primary.id),
                str(self.secondary.id),
            },
        )

    def test_guardian_list_does_not_expose_email(self):
        self._authenticate(self.primary)

        response = self.client.get(
            self.guardians_url,
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_200_OK,
        )

        for relationship in response.data:
            self.assertEqual(
                set(relationship.keys()),
                {
                    "id",
                    "guardian",
                    "role",
                    "status",
                    "created_at",
                },
            )

            self.assertEqual(
                set(relationship["guardian"].keys()),
                {
                    "id",
                    "alias",
                },
            )

            self.assertNotIn(
                "email",
                relationship["guardian"],
            )

    def test_family_membership_without_guardianship_returns_404(self):
        self._authenticate(self.member)

        response = self.client.get(
            self.guardians_url,
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_404_NOT_FOUND,
        )

    def test_primary_can_revoke_secondary(self):
        _add_continuity_replacement(
            family=self.family, child=self.child, creator=self.primary,
            label="api_st_primary_can_revoke_secondary",
        )

        self._authenticate(self.primary)

        response = self.client.post(
            self.revoke_url,
            {},
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_200_OK,
        )

        self.secondary_relationship.refresh_from_db()

        self.assertEqual(
            self.secondary_relationship.status,
            RelationshipStatus.REVOKED,
        )

        self.assertEqual(
            self.secondary_relationship.revoked_by,
            self.primary,
        )

        self.assertIsNotNone(
            self.secondary_relationship.revoked_at,
        )

        self.assertEqual(
            response.data["status"],
            RelationshipStatus.REVOKED,
        )

    def test_revoking_last_guardianship_removes_secondary_membership(self):
        _add_continuity_replacement(
            family=self.family, child=self.child, creator=self.primary,
            label="api_ip_removes_secondary_membership",
        )

        self._authenticate(self.primary)

        response = self.client.post(
            self.revoke_url,
            {},
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_200_OK,
        )

        membership = FamilyMembership.objects.get(
            family=self.family,
            user=self.secondary,
        )

        self.assertEqual(
            membership.status,
            MembershipStatus.REMOVED,
        )

    def test_secondary_cannot_revoke_another_guardian(self):
        self._authenticate(self.secondary)

        response = self.client.post(
            self.revoke_url,
            {},
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_403_FORBIDDEN,
        )

        self.secondary_relationship.refresh_from_db()

        self.assertEqual(
            self.secondary_relationship.status,
            RelationshipStatus.ACTIVE,
        )

    def test_revoke_relationship_from_other_child_returns_404(self):
        other_child = create_child_in_family(
            family=self.family,
            actor=self.primary,
            alias="guardian.api.other.child",
            birth_date=date(2016, 8, 20),
            pin=self.PIN,
        )

        other_secondary = register_adult(
            email="guardian.api.other.secondary@example.com",
            alias="guardian.api.other.secondary",
            password=self.PASSWORD,
        )

        FamilyMembership.objects.create(
            family=self.family,
            user=other_secondary,
            status=MembershipStatus.ACTIVE,
        )

        other_relationship = (
            GuardianRelationship.objects.create(
                family=self.family,
                guardian=other_secondary,
                child=other_child,
                role=GuardianRole.SECONDARY,
                status=RelationshipStatus.ACTIVE,
                created_by=self.primary,
            )
        )

        url = reverse(
            "families:guardian-revoke",
            kwargs={
                "family_id": self.family.id,
                "child_id": self.child.id,
                "relationship_id": other_relationship.id,
            },
        )

        self._authenticate(self.primary)

        response = self.client.post(
            url,
            {},
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_404_NOT_FOUND,
        )

    def test_primary_can_transfer_primary_to_secondary(self):
        self._authenticate(self.primary)

        response = self.client.post(
            self.transfer_url,
            {
                "relationship_id": str(
                    self.secondary_relationship.id
                ),
            },
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_200_OK,
        )

        self.primary_relationship.refresh_from_db()
        self.secondary_relationship.refresh_from_db()

        self.assertEqual(
            self.primary_relationship.role,
            GuardianRole.SECONDARY,
        )

        self.assertEqual(
            self.secondary_relationship.role,
            GuardianRole.PRIMARY,
        )

        self.assertEqual(
            response.data["id"],
            str(self.secondary_relationship.id),
        )

        self.assertEqual(
            response.data["role"],
            GuardianRole.PRIMARY,
        )

        active_primary_count = (
            GuardianRelationship.objects.filter(
                family=self.family,
                child=self.child,
                role=GuardianRole.PRIMARY,
                status=RelationshipStatus.ACTIVE,
            ).count()
        )

        self.assertEqual(
            active_primary_count,
            1,
        )

    def test_secondary_cannot_transfer_primary(self):
        self._authenticate(self.secondary)

        response = self.client.post(
            self.transfer_url,
            {
                "relationship_id": str(
                    self.primary_relationship.id
                ),
            },
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_403_FORBIDDEN,
        )

        self.primary_relationship.refresh_from_db()
        self.secondary_relationship.refresh_from_db()

        self.assertEqual(
            self.primary_relationship.role,
            GuardianRole.PRIMARY,
        )

        self.assertEqual(
            self.secondary_relationship.role,
            GuardianRole.SECONDARY,
        )

    def test_transfer_to_primary_relationship_returns_409(self):
        self._authenticate(self.primary)

        response = self.client.post(
            self.transfer_url,
            {
                "relationship_id": str(
                    self.primary_relationship.id
                ),
            },
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_409_CONFLICT,
        )

        self.primary_relationship.refresh_from_db()

        self.assertEqual(
            self.primary_relationship.role,
            GuardianRole.PRIMARY,
        )

    def test_transfer_with_invalid_uuid_returns_400(self):
        self._authenticate(self.primary)

        response = self.client.post(
            self.transfer_url,
            {
                "relationship_id": "invalid-uuid",
            },
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_400_BAD_REQUEST,
        )

        self.assertIn(
            "relationship_id",
            response.data,
        )

class GuardianInvitationAPITests(APITestCase):
    PASSWORD = "StrongPass-8472!x"
    PIN = "482731"

    def setUp(self):
        self.primary = register_adult(
            email="invitation.api.primary@example.com",
            alias="invitation.api.primary",
            password=self.PASSWORD,
        )

        self.invitee = register_adult(
            email="invitation.api.invitee@example.com",
            alias="invitation.api.invitee",
            password=self.PASSWORD,
        )

        self.other_adult = register_adult(
            email="invitation.api.other@example.com",
            alias="invitation.api.other",
            password=self.PASSWORD,
        )

        self.family = create_family(
            creator=self.primary,
            name="Familia Invitation API",
        )

        self.child = create_child_in_family(
            family=self.family,
            actor=self.primary,
            alias="invitation.api.child",
            birth_date=date(2015, 6, 15),
            pin=self.PIN,
        )

        self.child_invitations_url = reverse(
            "families:child-guardian-invitations",
            kwargs={
                "family_id": self.family.id,
                "child_id": self.child.id,
            },
        )

        self.received_url = reverse(
            "families:received-guardian-invitations",
        )

    def _authenticate(self, user):
        tokens = issue_auth_tokens(
            user=user,
        )

        self.client.credentials(
            HTTP_AUTHORIZATION=f"Bearer {tokens.access}"
        )

    def _create_invitation(self):
        self._authenticate(self.primary)

        response = self.client.post(
            self.child_invitations_url,
            {
                "invitee_email": self.invitee.email,
            },
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_201_CREATED,
        )

        return GuardianInvitation.objects.get(
            pk=response.data["id"],
        )

    def _action_url(self, invitation, action):
        return reverse(
            f"families:guardian-invitation-{action}",
            kwargs={
                "invitation_id": invitation.id,
            },
        )

    def test_without_access_token_returns_401(self):
        response = self.client.get(
            self.received_url,
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_401_UNAUTHORIZED,
        )

    def test_child_access_token_returns_403(self):
        self._authenticate(self.child)

        response = self.client.get(
            self.received_url,
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_403_FORBIDDEN,
        )

    def test_primary_can_create_guardian_invitation(self):
        self._authenticate(self.primary)

        response = self.client.post(
            self.child_invitations_url,
            {
                "invitee_email": self.invitee.email,
            },
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_201_CREATED,
        )

        invitation = GuardianInvitation.objects.get(
            pk=response.data["id"],
        )

        self.assertEqual(
            invitation.status,
            InvitationStatus.PENDING,
        )
        self.assertEqual(
            invitation.invited_by,
            self.primary,
        )
        self.assertEqual(
            invitation.invitee,
            self.invitee,
        )
        self.assertIsNone(
            invitation.resolved_at,
        )

    def test_create_invitation_response_does_not_expose_email(self):
        self._authenticate(self.primary)

        response = self.client.post(
            self.child_invitations_url,
            {
                "invitee_email": self.invitee.email,
            },
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_201_CREATED,
        )

        self.assertNotIn(
            "email",
            response.data["invitee"],
        )
        self.assertNotIn(
            "email",
            response.data["invited_by"],
        )
        self.assertNotIn(
            "invitee_email",
            response.data,
        )

    def test_nonexistent_email_returns_generic_400(self):
        self._authenticate(self.primary)

        response = self.client.post(
            self.child_invitations_url,
            {
                "invitee_email": "does.not.exist@example.com",
            },
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_400_BAD_REQUEST,
        )

        self.assertIn(
            "invitee_email",
            response.data,
        )

    def test_self_invitation_returns_same_generic_400(self):
        self._authenticate(self.primary)

        response = self.client.post(
            self.child_invitations_url,
            {
                "invitee_email": self.primary.email,
            },
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_400_BAD_REQUEST,
        )

        self.assertIn(
            "invitee_email",
            response.data,
        )

    def test_duplicate_pending_invitation_returns_409(self):
        self._authenticate(self.primary)

        first = self.client.post(
            self.child_invitations_url,
            {
                "invitee_email": self.invitee.email,
            },
            format="json",
        )

        self.assertEqual(
            first.status_code,
            status.HTTP_201_CREATED,
        )

        second = self.client.post(
            self.child_invitations_url,
            {
                "invitee_email": self.invitee.email,
            },
            format="json",
        )

        self.assertEqual(
            second.status_code,
            status.HTTP_409_CONFLICT,
        )

    def test_primary_can_list_pending_child_invitations(self):
        invitation = self._create_invitation()

        self._authenticate(self.primary)

        response = self.client.get(
            self.child_invitations_url,
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_200_OK,
        )

        returned_ids = {
            item["id"]
            for item in response.data
        }

        self.assertEqual(
            returned_ids,
            {
                str(invitation.id),
            },
        )

    def test_invitee_can_list_received_pending_invitation(self):
        invitation = self._create_invitation()

        self._authenticate(self.invitee)

        response = self.client.get(
            self.received_url,
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_200_OK,
        )

        returned_ids = {
            item["id"]
            for item in response.data
        }

        self.assertEqual(
            returned_ids,
            {
                str(invitation.id),
            },
        )

    def test_other_adult_does_not_receive_invitation(self):
        self._create_invitation()

        self._authenticate(self.other_adult)

        response = self.client.get(
            self.received_url,
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_200_OK,
        )

        self.assertEqual(
            response.data,
            [],
        )

    def test_expired_pending_invitation_is_hidden_from_received_get(self):
        invitation = self._create_invitation()

        GuardianInvitation.objects.filter(
            pk=invitation.pk,
        ).update(
            expires_at=timezone.now() - timedelta(seconds=1),
        )

        self._authenticate(self.invitee)

        response = self.client.get(
            self.received_url,
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_200_OK,
        )

        self.assertEqual(
            response.data,
            [],
        )

        invitation.refresh_from_db()

        self.assertEqual(
            invitation.status,
            InvitationStatus.PENDING,
        )

    def test_invitee_can_accept_invitation(self):
        invitation = self._create_invitation()

        self._authenticate(self.invitee)

        response = self.client.post(
            self._action_url(
                invitation,
                "accept",
            ),
            {},
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_200_OK,
        )

        invitation.refresh_from_db()

        self.assertEqual(
            invitation.status,
            InvitationStatus.ACCEPTED,
        )
        self.assertIsNotNone(
            invitation.resolved_at,
        )

        membership = FamilyMembership.objects.get(
            family=self.family,
            user=self.invitee,
        )

        self.assertEqual(
            membership.status,
            MembershipStatus.ACTIVE,
        )

        relationship = GuardianRelationship.objects.get(
            family=self.family,
            child=self.child,
            guardian=self.invitee,
        )

        self.assertEqual(
            relationship.role,
            GuardianRole.SECONDARY,
        )
        self.assertEqual(
            relationship.status,
            RelationshipStatus.ACTIVE,
        )

    def test_accept_reactivates_removed_membership(self):
        invitation = self._create_invitation()

        membership = FamilyMembership.objects.create(
            family=self.family,
            user=self.invitee,
            status=MembershipStatus.REMOVED,
        )

        self._authenticate(self.invitee)

        response = self.client.post(
            self._action_url(
                invitation,
                "accept",
            ),
            {},
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_200_OK,
        )

        membership.refresh_from_db()

        self.assertEqual(
            membership.status,
            MembershipStatus.ACTIVE,
        )

    def test_other_adult_cannot_accept_invitation(self):
        invitation = self._create_invitation()

        self._authenticate(self.other_adult)

        response = self.client.post(
            self._action_url(
                invitation,
                "accept",
            ),
            {},
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_404_NOT_FOUND,
        )

    def test_accepting_same_invitation_twice_returns_409(self):
        invitation = self._create_invitation()

        self._authenticate(self.invitee)

        first = self.client.post(
            self._action_url(
                invitation,
                "accept",
            ),
            {},
            format="json",
        )

        self.assertEqual(
            first.status_code,
            status.HTTP_200_OK,
        )

        second = self.client.post(
            self._action_url(
                invitation,
                "accept",
            ),
            {},
            format="json",
        )

        self.assertEqual(
            second.status_code,
            status.HTTP_409_CONFLICT,
        )

    def test_accepting_expired_invitation_returns_409_and_persists_expired(
        self,
    ):
        invitation = self._create_invitation()

        GuardianInvitation.objects.filter(
            pk=invitation.pk,
        ).update(
            expires_at=timezone.now() - timedelta(seconds=1),
        )

        self._authenticate(self.invitee)

        response = self.client.post(
            self._action_url(
                invitation,
                "accept",
            ),
            {},
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_409_CONFLICT,
        )

        invitation.refresh_from_db()

        self.assertEqual(
            invitation.status,
            InvitationStatus.EXPIRED,
        )
        self.assertIsNotNone(
            invitation.resolved_at,
        )

    def test_invitee_can_reject_invitation(self):
        invitation = self._create_invitation()

        self._authenticate(self.invitee)

        response = self.client.post(
            self._action_url(
                invitation,
                "reject",
            ),
            {},
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_200_OK,
        )

        invitation.refresh_from_db()

        self.assertEqual(
            invitation.status,
            InvitationStatus.REJECTED,
        )
        self.assertIsNotNone(
            invitation.resolved_at,
        )

        self.assertFalse(
            GuardianRelationship.objects.filter(
                family=self.family,
                child=self.child,
                guardian=self.invitee,
                status=RelationshipStatus.ACTIVE,
            ).exists()
        )

    def test_other_adult_cannot_reject_invitation(self):
        invitation = self._create_invitation()

        self._authenticate(self.other_adult)

        response = self.client.post(
            self._action_url(
                invitation,
                "reject",
            ),
            {},
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_404_NOT_FOUND,
        )

    def test_primary_can_cancel_pending_invitation(self):
        invitation = self._create_invitation()

        self._authenticate(self.primary)

        response = self.client.post(
            self._action_url(
                invitation,
                "cancel",
            ),
            {},
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_200_OK,
        )

        invitation.refresh_from_db()

        self.assertEqual(
            invitation.status,
            InvitationStatus.CANCELLED,
        )
        self.assertIsNotNone(
            invitation.resolved_at,
        )

    def test_non_primary_member_cannot_cancel_invitation(self):
        invitation = self._create_invitation()

        FamilyMembership.objects.create(
            family=self.family,
            user=self.other_adult,
            status=MembershipStatus.ACTIVE,
        )

        self._authenticate(self.other_adult)

        response = self.client.post(
            self._action_url(
                invitation,
                "cancel",
            ),
            {},
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_403_FORBIDDEN,
        )

    def test_cancel_expired_invitation_returns_409_and_persists_expired(
        self,
    ):
        invitation = self._create_invitation()

        GuardianInvitation.objects.filter(
            pk=invitation.pk,
        ).update(
            expires_at=timezone.now() - timedelta(seconds=1),
        )

        self._authenticate(self.primary)

        response = self.client.post(
            self._action_url(
                invitation,
                "cancel",
            ),
            {},
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_409_CONFLICT,
        )

        invitation.refresh_from_db()

        self.assertEqual(
            invitation.status,
            InvitationStatus.EXPIRED,
        )
        self.assertIsNotNone(
            invitation.resolved_at,
        )

    def test_child_cannot_create_guardian_invitation(self):
        self._authenticate(self.child)

        response = self.client.post(
            self.child_invitations_url,
            {
                "invitee_email": self.invitee.email,
            },
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_403_FORBIDDEN,
        )

        self.assertFalse(
            GuardianInvitation.objects.filter(
                family=self.family,
                child=self.child,
                invitee=self.invitee,
            ).exists()
        )

def _add_continuity_replacement(*, family, child, creator, label):
    """Tercer tutor distinto para los casos LEGACY donde la salida sigue permitida."""
    from hashlib import sha256
    label_key = sha256(label.encode("utf-8")).hexdigest()[:14]
    replacement = register_adult(
        email=f"continuity.{label_key}@example.com",
        alias=f"continuity.{label_key}",
        password="StrongPass-8472!x",
    )
    FamilyMembership.objects.create(
        family=family, user=replacement, status=MembershipStatus.ACTIVE,
    )
    return GuardianRelationship.objects.create(
        family=family, child=child, guardian=replacement,
        role=GuardianRole.SECONDARY, status=RelationshipStatus.ACTIVE,
        created_by=creator,
    )
