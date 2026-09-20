from datetime import date, timedelta
from unittest.mock import patch

from django.test import TestCase
from django.utils import timezone
from django.core.exceptions import ValidationError


from modules.accounts.services import (
    register_adult,
    register_child,
)
from modules.accounts.models import (
    ChildCredential,
    ChildProfile,
    UserType,
)
from modules.families.exceptions import (
    FamilyAccessDeniedError,
    FamilyCreatorNotEligibleError,
    FamilyNotActiveError,
    InvalidFamilyNameError,
    FamilyHasActiveChildrenError,
    FamilyHasPendingInvitationsError,
    FamilyRequiresAdultMemberError,
    PrimaryGuardianCannotLeaveError,
    PrimaryGuardianRequiredError,
    SecondaryGuardianRequiredError,
    PrimaryTransferTargetNotEligibleError,
    GuardianInvitationAlreadyPendingError,
    GuardianInvitationEligibilityError,
    GuardianInvitationAcceptanceConflictError,
    GuardianInvitationExpiredError,
    GuardianInvitationNotPendingError,
    GuardianInvitationRecipientRequiredError,
)
from modules.families.models import (
    Family,
    FamilyMembership,
    FamilyStatus,
    MembershipStatus,
    GuardianInvitation,
    InvitationStatus,
    GuardianRelationship,
    GuardianRole,
    RelationshipStatus,
)
from modules.families.services import (
    archive_family,
    create_child_in_family,
    create_family,
    leave_family,
    update_family,
    revoke_secondary_guardian,
    transfer_primary_guardian,
    create_guardian_invitation,
    accept_guardian_invitation,
    cancel_guardian_invitation,
    reject_guardian_invitation,
)


class CreateFamilyTests(TestCase):
    PASSWORD = "StrongPass-8472!x"
    PIN = "482731"

    def setUp(self):
        self.adult = register_adult(
            email="family.creator@example.com",
            alias="family.creator",
            password=self.PASSWORD,
        )

    def test_create_family_creates_family_and_active_creator_membership(self):
        family = create_family(
            creator=self.adult,
            name="Familia Demo",
        )

        self.assertEqual(family.name, "Familia Demo")
        self.assertEqual(family.status, FamilyStatus.ACTIVE)
        self.assertEqual(family.created_by, self.adult)
        self.assertIsNone(family.archived_by)
        self.assertIsNone(family.archived_at)

        membership = FamilyMembership.objects.get(
            family=family,
            user=self.adult,
        )

        self.assertEqual(
            membership.status,
            MembershipStatus.ACTIVE,
        )

        self.assertEqual(Family.objects.count(), 1)
        self.assertEqual(FamilyMembership.objects.count(), 1)

    def test_create_family_strips_surrounding_whitespace_from_name(self):
        family = create_family(
            creator=self.adult,
            name="   Familia Demo   ",
        )

        self.assertEqual(family.name, "Familia Demo")

    def test_create_family_rejects_blank_name(self):
        with self.assertRaises(InvalidFamilyNameError):
            create_family(
                creator=self.adult,
                name="   ",
            )

        self.assertEqual(Family.objects.count(), 0)
        self.assertEqual(FamilyMembership.objects.count(), 0)

    def test_create_family_rejects_name_longer_than_100_characters(self):
        with self.assertRaises(InvalidFamilyNameError):
            create_family(
                creator=self.adult,
                name="a" * 101,
            )

        self.assertEqual(Family.objects.count(), 0)
        self.assertEqual(FamilyMembership.objects.count(), 0)

    def test_create_family_rejects_child_creator(self):
        child = register_child(
            alias="family.child",
            birth_date=date(2015, 6, 15),
            pin=self.PIN,
        )

        with self.assertRaises(FamilyCreatorNotEligibleError):
            create_family(
                creator=child,
                name="Familia Infantil",
            )

        self.assertEqual(Family.objects.count(), 0)
        self.assertEqual(FamilyMembership.objects.count(), 0)

    def test_create_family_rejects_inactive_adult_creator(self):
        self.adult.is_active = False
        self.adult.save(
            update_fields=[
                "is_active",
                "updated_at",
            ]
        )

        with self.assertRaises(FamilyCreatorNotEligibleError):
            create_family(
                creator=self.adult,
                name="Familia Inactiva",
            )

        self.assertEqual(Family.objects.count(), 0)
        self.assertEqual(FamilyMembership.objects.count(), 0)

    def test_create_family_rolls_back_if_membership_creation_fails(self):
        with patch.object(
            FamilyMembership,
            "save",
            side_effect=RuntimeError("membership creation failed"),
        ):
            with self.assertRaises(RuntimeError):
                create_family(
                    creator=self.adult,
                    name="Familia Rollback",
                )

        self.assertEqual(Family.objects.count(), 0)
        self.assertEqual(FamilyMembership.objects.count(), 0)

class UpdateFamilyTests(TestCase):
    PASSWORD = "StrongPass-8472!x"
    PIN = "482731"

    def setUp(self):
        self.creator = register_adult(
            email="update.creator@example.com",
            alias="update.creator",
            password=self.PASSWORD,
        )

        self.family = create_family(
            creator=self.creator,
            name="Familia Original",
        )

    def test_update_family_changes_name_for_active_member(self):
        updated_family = update_family(
            family=self.family,
            actor=self.creator,
            name="Familia Actualizada",
        )

        self.assertEqual(updated_family.name, "Familia Actualizada")

        self.family.refresh_from_db()
        self.assertEqual(self.family.name, "Familia Actualizada")

    def test_update_family_strips_surrounding_whitespace(self):
        updated_family = update_family(
            family=self.family,
            actor=self.creator,
            name="   Familia Actualizada   ",
        )

        self.assertEqual(updated_family.name, "Familia Actualizada")

    def test_update_family_allows_other_active_adult_member(self):
        other_adult = register_adult(
            email="update.member@example.com",
            alias="update.member",
            password=self.PASSWORD,
        )

        FamilyMembership.objects.create(
            family=self.family,
            user=other_adult,
            status=MembershipStatus.ACTIVE,
        )

        updated_family = update_family(
            family=self.family,
            actor=other_adult,
            name="Actualizada por miembro",
        )

        self.assertEqual(
            updated_family.name,
            "Actualizada por miembro",
        )

    def test_update_family_rejects_adult_without_membership(self):
        outsider = register_adult(
            email="update.outsider@example.com",
            alias="update.outsider",
            password=self.PASSWORD,
        )

        with self.assertRaises(FamilyAccessDeniedError):
            update_family(
                family=self.family,
                actor=outsider,
                name="Cambio no autorizado",
            )

        self.family.refresh_from_db()
        self.assertEqual(self.family.name, "Familia Original")

    def test_update_family_rejects_child(self):
        child = register_child(
            alias="update.child",
            birth_date=date(2015, 6, 15),
            pin=self.PIN,
        )

        with self.assertRaises(FamilyAccessDeniedError):
            update_family(
                family=self.family,
                actor=child,
                name="Cambio infantil",
            )

        self.family.refresh_from_db()
        self.assertEqual(self.family.name, "Familia Original")

    def test_update_family_rejects_inactive_adult_member(self):
        self.creator.is_active = False
        self.creator.save(
            update_fields=[
                "is_active",
                "updated_at",
            ]
        )

        with self.assertRaises(FamilyAccessDeniedError):
            update_family(
                family=self.family,
                actor=self.creator,
                name="Cambio inactivo",
            )

        self.family.refresh_from_db()
        self.assertEqual(self.family.name, "Familia Original")

    def test_update_family_rejects_archived_family(self):
        self.family.status = FamilyStatus.ARCHIVED
        self.family.archived_by = self.creator
        self.family.archived_at = timezone.now()
        self.family.save(
            update_fields=[
                "status",
                "archived_by",
                "archived_at",
                "updated_at",
            ]
        )

        with self.assertRaises(FamilyNotActiveError):
            update_family(
                family=self.family,
                actor=self.creator,
                name="No debería cambiar",
            )

        self.family.refresh_from_db()
        self.assertEqual(self.family.name, "Familia Original")

    def test_update_family_rejects_blank_name(self):
        with self.assertRaises(InvalidFamilyNameError):
            update_family(
                family=self.family,
                actor=self.creator,
                name="   ",
            )

        self.family.refresh_from_db()
        self.assertEqual(self.family.name, "Familia Original")

    def test_update_family_rejects_name_longer_than_100_characters(self):
        with self.assertRaises(InvalidFamilyNameError):
            update_family(
                family=self.family,
                actor=self.creator,
                name="a" * 101,
            )

        self.family.refresh_from_db()
        self.assertEqual(self.family.name, "Familia Original")

class ArchiveFamilyTests(TestCase):
    PASSWORD = "StrongPass-8472!x"
    PIN = "482731"

    def setUp(self):
        self.creator = register_adult(
            email="archive.creator@example.com",
            alias="archive.creator",
            password=self.PASSWORD,
        )

        self.family = create_family(
            creator=self.creator,
            name="Familia Archivado",
        )

    def test_archive_family_archives_empty_active_family(self):
        archived_family = archive_family(
            family=self.family,
            actor=self.creator,
        )

        self.assertEqual(
            archived_family.status,
            FamilyStatus.ARCHIVED,
        )
        self.assertEqual(
            archived_family.archived_by,
            self.creator,
        )
        self.assertIsNotNone(archived_family.archived_at)

        self.family.refresh_from_db()

        self.assertEqual(
            self.family.status,
            FamilyStatus.ARCHIVED,
        )
        self.assertEqual(
            self.family.archived_by,
            self.creator,
        )
        self.assertIsNotNone(self.family.archived_at)

    def test_archive_family_preserves_existing_memberships(self):
        archive_family(
            family=self.family,
            actor=self.creator,
        )

        membership = FamilyMembership.objects.get(
            family=self.family,
            user=self.creator,
        )

        self.assertEqual(
            membership.status,
            MembershipStatus.ACTIVE,
        )

    def test_archive_family_allows_other_active_adult_member(self):
        other_adult = register_adult(
            email="archive.member@example.com",
            alias="archive.member",
            password=self.PASSWORD,
        )

        FamilyMembership.objects.create(
            family=self.family,
            user=other_adult,
            status=MembershipStatus.ACTIVE,
        )

        archived_family = archive_family(
            family=self.family,
            actor=other_adult,
        )

        self.assertEqual(
            archived_family.status,
            FamilyStatus.ARCHIVED,
        )
        self.assertEqual(
            archived_family.archived_by,
            other_adult,
        )

    def test_archive_family_rejects_adult_without_membership(self):
        outsider = register_adult(
            email="archive.outsider@example.com",
            alias="archive.outsider",
            password=self.PASSWORD,
        )

        with self.assertRaises(FamilyAccessDeniedError):
            archive_family(
                family=self.family,
                actor=outsider,
            )

        self.family.refresh_from_db()
        self.assertEqual(
            self.family.status,
            FamilyStatus.ACTIVE,
        )

    def test_archive_family_rejects_inactive_adult_member(self):
        self.creator.is_active = False
        self.creator.save(
            update_fields=[
                "is_active",
                "updated_at",
            ]
        )

        with self.assertRaises(FamilyAccessDeniedError):
            archive_family(
                family=self.family,
                actor=self.creator,
            )

        self.family.refresh_from_db()
        self.assertEqual(
            self.family.status,
            FamilyStatus.ACTIVE,
        )

    def test_archive_family_rejects_already_archived_family(self):
        self.family.status = FamilyStatus.ARCHIVED
        self.family.archived_by = self.creator
        self.family.archived_at = timezone.now()
        self.family.save(
            update_fields=[
                "status",
                "archived_by",
                "archived_at",
                "updated_at",
            ]
        )

        with self.assertRaises(FamilyNotActiveError):
            archive_family(
                family=self.family,
                actor=self.creator,
            )

    def test_archive_family_rejects_family_with_active_child(self):
        child = register_child(
            alias="archive.child",
            birth_date=date(2015, 6, 15),
            pin=self.PIN,
        )

        FamilyMembership.objects.create(
            family=self.family,
            user=child,
            status=MembershipStatus.ACTIVE,
        )

        with self.assertRaises(FamilyHasActiveChildrenError):
            archive_family(
                family=self.family,
                actor=self.creator,
            )

        self.family.refresh_from_db()
        self.assertEqual(
            self.family.status,
            FamilyStatus.ACTIVE,
        )

    def test_archive_family_rejects_pending_guardian_invitation(self):
        invitee = register_adult(
            email="archive.invitee@example.com",
            alias="archive.invitee",
            password=self.PASSWORD,
        )

        invitation = GuardianInvitation.objects.create(
            family=self.family,
            child=register_child(
                alias="archive.invitation.child",
                birth_date=date(2015, 6, 15),
                pin=self.PIN,
            ),
            invited_by=self.creator,
            invitee=invitee,
            status=InvitationStatus.PENDING,
            expires_at=timezone.now() + timedelta(days=7),
        )

        with self.assertRaises(FamilyHasPendingInvitationsError):
            archive_family(
                family=self.family,
                actor=self.creator,
            )

        invitation.refresh_from_db()
        self.family.refresh_from_db()

        self.assertEqual(
            invitation.status,
            InvitationStatus.PENDING,
        )
        self.assertEqual(
            self.family.status,
            FamilyStatus.ACTIVE,
        )

    def test_expired_pending_invitation_is_expired_and_does_not_block_archive(self):
        invitee = register_adult(
            email="archive.expired@example.com",
            alias="archive.expired",
            password=self.PASSWORD,
        )

        invitation = GuardianInvitation.objects.create(
            family=self.family,
            child=register_child(
                alias="archive.expired.child",
                birth_date=date(2015, 6, 15),
                pin=self.PIN,
            ),
            invited_by=self.creator,
            invitee=invitee,
            status=InvitationStatus.PENDING,
            expires_at=timezone.now() - timedelta(seconds=1),
        )

        archived_family = archive_family(
            family=self.family,
            actor=self.creator,
        )

        invitation.refresh_from_db()

        self.assertEqual(
            invitation.status,
            InvitationStatus.EXPIRED,
        )
        self.assertIsNotNone(invitation.resolved_at)
        self.assertEqual(
            archived_family.status,
            FamilyStatus.ARCHIVED,
        )

    def test_expired_invitation_is_persisted_even_if_another_pending_invitation_blocks_archive(
        self,
    ):
        expired_invitee = register_adult(
            email="archive.expired.second@example.com",
            alias="archive.expired.second",
            password=self.PASSWORD,
        )

        pending_invitee = register_adult(
            email="archive.pending.second@example.com",
            alias="archive.pending.second",
            password=self.PASSWORD,
        )

        child = register_child(
            alias="archive.mixed.child",
            birth_date=date(2015, 6, 15),
            pin=self.PIN,
        )

        expired_invitation = GuardianInvitation.objects.create(
            family=self.family,
            child=child,
            invited_by=self.creator,
            invitee=expired_invitee,
            status=InvitationStatus.PENDING,
            expires_at=timezone.now() - timedelta(seconds=1),
        )

        pending_invitation = GuardianInvitation.objects.create(
            family=self.family,
            child=child,
            invited_by=self.creator,
            invitee=pending_invitee,
            status=InvitationStatus.PENDING,
            expires_at=timezone.now() + timedelta(days=7),
        )

        with self.assertRaises(FamilyHasPendingInvitationsError):
            archive_family(
                family=self.family,
                actor=self.creator,
            )

        expired_invitation.refresh_from_db()
        pending_invitation.refresh_from_db()
        self.family.refresh_from_db()

        self.assertEqual(
            expired_invitation.status,
            InvitationStatus.EXPIRED,
        )
        self.assertIsNotNone(
            expired_invitation.resolved_at,
        )

        self.assertEqual(
            pending_invitation.status,
            InvitationStatus.PENDING,
        )

        self.assertEqual(
            self.family.status,
            FamilyStatus.ACTIVE,
        )

class LeaveFamilyTests(TestCase):
    PASSWORD = "StrongPass-8472!x"
    PIN = "482731"

    def setUp(self):
        self.creator = register_adult(
            email="leave.creator@example.com",
            alias="leave.creator",
            password=self.PASSWORD,
        )

        self.family = create_family(
            creator=self.creator,
            name="Familia Leave",
        )

        self.member = register_adult(
            email="leave.member@example.com",
            alias="leave.member",
            password=self.PASSWORD,
        )

        self.membership = FamilyMembership.objects.create(
            family=self.family,
            user=self.member,
            status=MembershipStatus.ACTIVE,
        )

    def _create_child(self, *, alias):
        child = register_child(
            alias=alias,
            birth_date=date(2015, 6, 15),
            pin=self.PIN,
        )

        FamilyMembership.objects.create(
            family=self.family,
            user=child,
            status=MembershipStatus.ACTIVE,
        )

        return child

    def test_leave_family_marks_membership_removed(self):
        result = leave_family(
            family=self.family,
            actor=self.member,
        )

        self.assertIsNone(result)

        self.membership.refresh_from_db()

        self.assertEqual(
            self.membership.status,
            MembershipStatus.REMOVED,
        )

    def test_leave_family_revokes_active_secondary_relationships(self):
        child = self._create_child(
            alias="leave.secondary.child",
        )

        primary = GuardianRelationship.objects.create(
            family=self.family,
            guardian=self.creator,
            child=child,
            role=GuardianRole.PRIMARY,
            status=RelationshipStatus.ACTIVE,
            created_by=self.creator,
        )

        secondary = GuardianRelationship.objects.create(
            family=self.family,
            guardian=self.member,
            child=child,
            role=GuardianRole.SECONDARY,
            status=RelationshipStatus.ACTIVE,
            created_by=self.creator,
        )

        _add_continuity_replacement(
            family=self.family, child=child, creator=self.creator,
            label="leave_tive_secondary_relationships",
        )

        leave_family(
            family=self.family,
            actor=self.member,
        )

        primary.refresh_from_db()
        secondary.refresh_from_db()
        self.membership.refresh_from_db()

        self.assertEqual(
            primary.status,
            RelationshipStatus.ACTIVE,
        )

        self.assertEqual(
            secondary.status,
            RelationshipStatus.REVOKED,
        )
        self.assertEqual(
            secondary.revoked_by,
            self.member,
        )
        self.assertIsNotNone(
            secondary.revoked_at,
        )

        self.assertEqual(
            self.membership.status,
            MembershipStatus.REMOVED,
        )

    def test_primary_guardian_cannot_leave_family(self):
        child = self._create_child(
            alias="leave.primary.child",
        )

        relationship = GuardianRelationship.objects.create(
            family=self.family,
            guardian=self.member,
            child=child,
            role=GuardianRole.PRIMARY,
            status=RelationshipStatus.ACTIVE,
            created_by=self.member,
        )

        with self.assertRaises(PrimaryGuardianCannotLeaveError):
            leave_family(
                family=self.family,
                actor=self.member,
            )

        relationship.refresh_from_db()
        self.membership.refresh_from_db()

        self.assertEqual(
            relationship.status,
            RelationshipStatus.ACTIVE,
        )
        self.assertEqual(
            self.membership.status,
            MembershipStatus.ACTIVE,
        )

    def test_primary_relationship_blocks_leave_before_secondary_revocation(self):
        primary_child = self._create_child(
            alias="leave.mixed.primary",
        )

        secondary_child = self._create_child(
            alias="leave.mixed.secondary",
        )

        GuardianRelationship.objects.create(
            family=self.family,
            guardian=self.member,
            child=primary_child,
            role=GuardianRole.PRIMARY,
            status=RelationshipStatus.ACTIVE,
            created_by=self.member,
        )

        secondary = GuardianRelationship.objects.create(
            family=self.family,
            guardian=self.member,
            child=secondary_child,
            role=GuardianRole.SECONDARY,
            status=RelationshipStatus.ACTIVE,
            created_by=self.creator,
        )

        with self.assertRaises(PrimaryGuardianCannotLeaveError):
            leave_family(
                family=self.family,
                actor=self.member,
            )

        secondary.refresh_from_db()
        self.membership.refresh_from_db()

        self.assertEqual(
            secondary.status,
            RelationshipStatus.ACTIVE,
        )
        self.assertEqual(
            self.membership.status,
            MembershipStatus.ACTIVE,
        )

    def test_last_active_adult_member_cannot_leave(self):
        self.membership.status = MembershipStatus.REMOVED
        self.membership.save(
            update_fields=[
                "status",
                "updated_at",
            ]
        )

        creator_membership = FamilyMembership.objects.get(
            family=self.family,
            user=self.creator,
        )

        with self.assertRaises(FamilyRequiresAdultMemberError):
            leave_family(
                family=self.family,
                actor=self.creator,
            )

        creator_membership.refresh_from_db()

        self.assertEqual(
            creator_membership.status,
            MembershipStatus.ACTIVE,
        )

    def test_adult_without_membership_cannot_leave(self):
        outsider = register_adult(
            email="leave.outsider@example.com",
            alias="leave.outsider",
            password=self.PASSWORD,
        )

        with self.assertRaises(FamilyAccessDeniedError):
            leave_family(
                family=self.family,
                actor=outsider,
            )

    def test_inactive_adult_cannot_leave(self):
        self.member.is_active = False
        self.member.save(
            update_fields=[
                "is_active",
                "updated_at",
            ]
        )

        with self.assertRaises(FamilyAccessDeniedError):
            leave_family(
                family=self.family,
                actor=self.member,
            )

        self.membership.refresh_from_db()

        self.assertEqual(
            self.membership.status,
            MembershipStatus.ACTIVE,
        )

    def test_archived_family_cannot_be_left(self):
        self.family.status = FamilyStatus.ARCHIVED
        self.family.archived_by = self.creator
        self.family.archived_at = timezone.now()
        self.family.save(
            update_fields=[
                "status",
                "archived_by",
                "archived_at",
                "updated_at",
            ]
        )

        with self.assertRaises(FamilyNotActiveError):
            leave_family(
                family=self.family,
                actor=self.member,
            )

        self.membership.refresh_from_db()

        self.assertEqual(
            self.membership.status,
            MembershipStatus.ACTIVE,
        )

    def test_leave_family_rolls_back_secondary_revocation_if_membership_save_fails(
        self,
    ):
        child = self._create_child(
            alias="leave.rollback.child",
        )

        # PRIMARY vigente requerido para que la salida
        # conserve dos tutores elegibles y permita
        # alcanzar el fallo simulado de la membresia.

        GuardianRelationship.objects.create(
            family=self.family,
            guardian=self.creator,
            child=child,
            role=GuardianRole.PRIMARY,
            status=RelationshipStatus.ACTIVE,
            created_by=self.creator,
        )

        secondary = GuardianRelationship.objects.create(
            family=self.family,
            guardian=self.member,
            child=child,
            role=GuardianRole.SECONDARY,
            status=RelationshipStatus.ACTIVE,
            created_by=self.creator,
        )

        _add_continuity_replacement(
            family=self.family, child=child, creator=self.creator,
            label="leave_ion_if_membership_save_fails",
        )

        with patch.object(
            FamilyMembership,
            "save",
            side_effect=RuntimeError("membership update failed"),
        ):
            with self.assertRaises(RuntimeError):
                leave_family(
                    family=self.family,
                    actor=self.member,
                )

        secondary.refresh_from_db()

        membership = FamilyMembership.objects.get(
            family=self.family,
            user=self.member,
        )

        self.assertEqual(
            secondary.status,
            RelationshipStatus.ACTIVE,
        )
        self.assertIsNone(
            secondary.revoked_by,
        )
        self.assertIsNone(
            secondary.revoked_at,
        )

        self.assertEqual(
            membership.status,
            MembershipStatus.ACTIVE,
        )

    def test_former_primary_can_leave_after_transferring_primary(self):
        child = self._create_child(
            alias="leave.transfer.child",
        )

        primary_relationship = GuardianRelationship.objects.create(
            family=self.family,
            guardian=self.creator,
            child=child,
            role=GuardianRole.PRIMARY,
            status=RelationshipStatus.ACTIVE,
            created_by=self.creator,
        )

        secondary_relationship = GuardianRelationship.objects.create(
            family=self.family,
            guardian=self.member,
            child=child,
            role=GuardianRole.SECONDARY,
            status=RelationshipStatus.ACTIVE,
            created_by=self.creator,
        )

        transfer_primary_guardian(
            family=self.family,
            child=child,
            actor=self.creator,
            target_relationship=secondary_relationship,
        )

        _add_continuity_replacement(
            family=self.family, child=child, creator=self.creator,
            label="leave_e_after_transferring_primary",
        )

        leave_family(
            family=self.family,
            actor=self.creator,
        )

        creator_membership = FamilyMembership.objects.get(
            family=self.family,
            user=self.creator,
        )

        primary_relationship.refresh_from_db()
        secondary_relationship.refresh_from_db()

        self.assertEqual(
            creator_membership.status,
            MembershipStatus.REMOVED,
        )

        self.assertEqual(
            primary_relationship.role,
            GuardianRole.SECONDARY,
        )
        self.assertEqual(
            primary_relationship.status,
            RelationshipStatus.REVOKED,
        )

        self.assertEqual(
            secondary_relationship.role,
            GuardianRole.PRIMARY,
        )
        self.assertEqual(
            secondary_relationship.status,
            RelationshipStatus.ACTIVE,
        )

class CreateChildInFamilyTests(TestCase):
    PASSWORD = "StrongPass-8472!x"
    PIN = "482731"

    def setUp(self):
        self.creator = register_adult(
            email="child.family.creator@example.com",
            alias="child.family.creator",
            password=self.PASSWORD,
        )

        self.family = create_family(
            creator=self.creator,
            name="Familia Child",
        )

    def test_create_child_in_family_creates_complete_child_structure(self):
        child = create_child_in_family(
            family=self.family,
            actor=self.creator,
            alias="family.new.child",
            birth_date=date(2015, 6, 15),
            pin=self.PIN,
        )

        self.assertEqual(
            child.user_type,
            UserType.CHILD,
        )

        profile = ChildProfile.objects.get(
            user=child,
        )

        credential = ChildCredential.objects.get(
            user=child,
        )

        membership = FamilyMembership.objects.get(
            family=self.family,
            user=child,
        )

        relationship = GuardianRelationship.objects.get(
            family=self.family,
            guardian=self.creator,
            child=child,
        )

        self.assertEqual(
            profile.birth_date,
            date(2015, 6, 15),
        )

        self.assertTrue(
            credential.check_pin(self.PIN),
        )

        self.assertEqual(
            membership.status,
            MembershipStatus.ACTIVE,
        )

        self.assertEqual(
            relationship.role,
            GuardianRole.PRIMARY,
        )
        self.assertEqual(
            relationship.status,
            RelationshipStatus.ACTIVE,
        )
        self.assertEqual(
            relationship.created_by,
            self.creator,
        )

    def test_other_active_adult_member_can_create_child(self):
        member = register_adult(
            email="child.family.member@example.com",
            alias="child.family.member",
            password=self.PASSWORD,
        )

        FamilyMembership.objects.create(
            family=self.family,
            user=member,
            status=MembershipStatus.ACTIVE,
        )

        child = create_child_in_family(
            family=self.family,
            actor=member,
            alias="family.member.child",
            birth_date=date(2015, 6, 15),
            pin=self.PIN,
        )

        relationship = GuardianRelationship.objects.get(
            family=self.family,
            child=child,
        )

        self.assertEqual(
            relationship.guardian,
            member,
        )
        self.assertEqual(
            relationship.role,
            GuardianRole.PRIMARY,
        )

    def test_adult_without_active_membership_cannot_create_child(self):
        outsider = register_adult(
            email="child.family.outsider@example.com",
            alias="child.family.outsider",
            password=self.PASSWORD,
        )

        with self.assertRaises(FamilyAccessDeniedError):
            create_child_in_family(
                family=self.family,
                actor=outsider,
                alias="family.outsider.child",
                birth_date=date(2015, 6, 15),
                pin=self.PIN,
            )

        self.assertFalse(
            ChildProfile.objects.filter(
                user__alias="family.outsider.child",
            ).exists()
        )

    def test_child_cannot_create_child_in_family(self):
        actor = register_child(
            alias="family.actor.child",
            birth_date=date(2014, 4, 10),
            pin=self.PIN,
        )

        with self.assertRaises(FamilyAccessDeniedError):
            create_child_in_family(
                family=self.family,
                actor=actor,
                alias="family.forbidden.child",
                birth_date=date(2015, 6, 15),
                pin=self.PIN,
            )

        self.assertFalse(
            ChildProfile.objects.filter(
                user__alias="family.forbidden.child",
            ).exists()
        )

    def test_inactive_adult_cannot_create_child(self):
        self.creator.is_active = False
        self.creator.save(
            update_fields=[
                "is_active",
                "updated_at",
            ]
        )

        with self.assertRaises(FamilyAccessDeniedError):
            create_child_in_family(
                family=self.family,
                actor=self.creator,
                alias="family.inactive.child",
                birth_date=date(2015, 6, 15),
                pin=self.PIN,
            )

        self.assertFalse(
            ChildProfile.objects.filter(
                user__alias="family.inactive.child",
            ).exists()
        )

    def test_archived_family_rejects_child_creation(self):
        self.family.status = FamilyStatus.ARCHIVED
        self.family.archived_by = self.creator
        self.family.archived_at = timezone.now()
        self.family.save(
            update_fields=[
                "status",
                "archived_by",
                "archived_at",
                "updated_at",
            ]
        )

        with self.assertRaises(FamilyNotActiveError):
            create_child_in_family(
                family=self.family,
                actor=self.creator,
                alias="family.archived.child",
                birth_date=date(2015, 6, 15),
                pin=self.PIN,
            )

        self.assertFalse(
            ChildProfile.objects.filter(
                user__alias="family.archived.child",
            ).exists()
        )

    def test_invalid_child_data_rolls_back_complete_family_creation(self):
        with self.assertRaises(ValidationError):
            create_child_in_family(
                family=self.family,
                actor=self.creator,
                alias="family.invalid.pin",
                birth_date=date(2015, 6, 15),
                pin="123456",
            )

        self.assertFalse(
            ChildProfile.objects.filter(
                user__alias="family.invalid.pin",
            ).exists()
        )

        self.assertFalse(
            FamilyMembership.objects.filter(
                family=self.family,
                user__alias="family.invalid.pin",
            ).exists()
        )

        self.assertFalse(
            GuardianRelationship.objects.filter(
                family=self.family,
                child__alias="family.invalid.pin",
            ).exists()
        )

    def test_membership_failure_rolls_back_complete_child_identity(self):
        with patch.object(
            FamilyMembership,
            "save",
            side_effect=RuntimeError("child membership failed"),
        ):
            with self.assertRaises(RuntimeError):
                create_child_in_family(
                    family=self.family,
                    actor=self.creator,
                    alias="family.membership.rollback",
                    birth_date=date(2015, 6, 15),
                    pin=self.PIN,
                )

        self.assertFalse(
            ChildProfile.objects.filter(
                user__alias="family.membership.rollback",
            ).exists()
        )

        self.assertFalse(
            ChildCredential.objects.filter(
                user__alias="family.membership.rollback",
            ).exists()
        )

        self.assertFalse(
            FamilyMembership.objects.filter(
                family=self.family,
                user__alias="family.membership.rollback",
            ).exists()
        )

        self.assertFalse(
            GuardianRelationship.objects.filter(
                family=self.family,
                child__alias="family.membership.rollback",
            ).exists()
        )

    def test_relationship_failure_rolls_back_child_and_membership(self):
        with patch.object(
            GuardianRelationship,
            "save",
            side_effect=RuntimeError("primary relationship failed"),
        ):
            with self.assertRaises(RuntimeError):
                create_child_in_family(
                    family=self.family,
                    actor=self.creator,
                    alias="family.relationship.rollback",
                    birth_date=date(2015, 6, 15),
                    pin=self.PIN,
                )

        self.assertFalse(
            ChildProfile.objects.filter(
                user__alias="family.relationship.rollback",
            ).exists()
        )

        self.assertFalse(
            ChildCredential.objects.filter(
                user__alias="family.relationship.rollback",
            ).exists()
        )

        self.assertFalse(
            FamilyMembership.objects.filter(
                family=self.family,
                user__alias="family.relationship.rollback",
            ).exists()
        )

        self.assertFalse(
            GuardianRelationship.objects.filter(
                family=self.family,
                child__alias="family.relationship.rollback",
            ).exists()
        )

class RevokeSecondaryGuardianTests(TestCase):
    PASSWORD = "StrongPass-8472!x"
    PIN = "482731"

    def setUp(self):
        self.primary = register_adult(
            email="revoke.primary@example.com",
            alias="revoke.primary",
            password=self.PASSWORD,
        )

        self.family = create_family(
            creator=self.primary,
            name="Familia Revoke",
        )

        self.secondary = register_adult(
            email="revoke.secondary@example.com",
            alias="revoke.secondary",
            password=self.PASSWORD,
        )

        self.secondary_membership = FamilyMembership.objects.create(
            family=self.family,
            user=self.secondary,
            status=MembershipStatus.ACTIVE,
        )

        self.child = create_child_in_family(
            family=self.family,
            actor=self.primary,
            alias="revoke.child",
            birth_date=date(2015, 6, 15),
            pin=self.PIN,
        )

        self.secondary_relationship = GuardianRelationship.objects.create(
            family=self.family,
            guardian=self.secondary,
            child=self.child,
            role=GuardianRole.SECONDARY,
            status=RelationshipStatus.ACTIVE,
            created_by=self.primary,
        )
        _add_continuity_replacement(
            family=self.family, child=self.child, creator=self.primary,
            label="revoke_class",
        )


    def test_primary_can_revoke_active_secondary_guardian(self):
        relationship = revoke_secondary_guardian(
            family=self.family,
            child=self.child,
            relationship=self.secondary_relationship,
            actor=self.primary,
        )

        self.assertEqual(
            relationship.status,
            RelationshipStatus.REVOKED,
        )
        self.assertEqual(
            relationship.revoked_by,
            self.primary,
        )
        self.assertIsNotNone(
            relationship.revoked_at,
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

    def test_last_active_guardianship_removes_secondary_membership(self):
        revoke_secondary_guardian(
            family=self.family,
            child=self.child,
            relationship=self.secondary_relationship,
            actor=self.primary,
        )

        self.secondary_membership.refresh_from_db()

        self.assertEqual(
            self.secondary_membership.status,
            MembershipStatus.REMOVED,
        )

    def test_membership_remains_active_if_guardian_has_another_active_relationship(
        self,
    ):
        other_child = create_child_in_family(
            family=self.family,
            actor=self.primary,
            alias="revoke.other.child",
            birth_date=date(2016, 4, 20),
            pin=self.PIN,
        )

        other_relationship = GuardianRelationship.objects.create(
            family=self.family,
            guardian=self.secondary,
            child=other_child,
            role=GuardianRole.SECONDARY,
            status=RelationshipStatus.ACTIVE,
            created_by=self.primary,
        )

        revoke_secondary_guardian(
            family=self.family,
            child=self.child,
            relationship=self.secondary_relationship,
            actor=self.primary,
        )

        self.secondary_membership.refresh_from_db()
        other_relationship.refresh_from_db()

        self.assertEqual(
            self.secondary_membership.status,
            MembershipStatus.ACTIVE,
        )
        self.assertEqual(
            other_relationship.status,
            RelationshipStatus.ACTIVE,
        )

    def test_secondary_guardian_cannot_revoke_another_secondary(self):
        other_secondary = register_adult(
            email="revoke.other.secondary@example.com",
            alias="revoke.other.secondary",
            password=self.PASSWORD,
        )

        FamilyMembership.objects.create(
            family=self.family,
            user=other_secondary,
            status=MembershipStatus.ACTIVE,
        )

        other_relationship = GuardianRelationship.objects.create(
            family=self.family,
            guardian=other_secondary,
            child=self.child,
            role=GuardianRole.SECONDARY,
            status=RelationshipStatus.ACTIVE,
            created_by=self.primary,
        )

        with self.assertRaises(PrimaryGuardianRequiredError):
            revoke_secondary_guardian(
                family=self.family,
                child=self.child,
                relationship=other_relationship,
                actor=self.secondary,
            )

        other_relationship.refresh_from_db()

        self.assertEqual(
            other_relationship.status,
            RelationshipStatus.ACTIVE,
        )

    def test_adult_without_membership_cannot_revoke_secondary(self):
        outsider = register_adult(
            email="revoke.outsider@example.com",
            alias="revoke.outsider",
            password=self.PASSWORD,
        )

        with self.assertRaises(FamilyAccessDeniedError):
            revoke_secondary_guardian(
                family=self.family,
                child=self.child,
                relationship=self.secondary_relationship,
                actor=outsider,
            )

        self.secondary_relationship.refresh_from_db()

        self.assertEqual(
            self.secondary_relationship.status,
            RelationshipStatus.ACTIVE,
        )

    def test_primary_relationship_cannot_be_revoked_as_secondary(self):
        primary_relationship = GuardianRelationship.objects.get(
            family=self.family,
            guardian=self.primary,
            child=self.child,
            role=GuardianRole.PRIMARY,
            status=RelationshipStatus.ACTIVE,
        )

        with self.assertRaises(SecondaryGuardianRequiredError):
            revoke_secondary_guardian(
                family=self.family,
                child=self.child,
                relationship=primary_relationship,
                actor=self.primary,
            )

        primary_relationship.refresh_from_db()

        self.assertEqual(
            primary_relationship.status,
            RelationshipStatus.ACTIVE,
        )

    def test_relationship_for_different_child_is_rejected(self):
        other_child = create_child_in_family(
            family=self.family,
            actor=self.primary,
            alias="revoke.mismatch.child",
            birth_date=date(2016, 7, 10),
            pin=self.PIN,
        )

        other_relationship = GuardianRelationship.objects.create(
            family=self.family,
            guardian=self.secondary,
            child=other_child,
            role=GuardianRole.SECONDARY,
            status=RelationshipStatus.ACTIVE,
            created_by=self.primary,
        )

        with self.assertRaises(SecondaryGuardianRequiredError):
            revoke_secondary_guardian(
                family=self.family,
                child=self.child,
                relationship=other_relationship,
                actor=self.primary,
            )

        other_relationship.refresh_from_db()

        self.assertEqual(
            other_relationship.status,
            RelationshipStatus.ACTIVE,
        )

    def test_archived_family_rejects_secondary_revocation(self):
        self.family.status = FamilyStatus.ARCHIVED
        self.family.archived_by = self.primary
        self.family.archived_at = timezone.now()
        self.family.save(
            update_fields=[
                "status",
                "archived_by",
                "archived_at",
                "updated_at",
            ]
        )

        with self.assertRaises(FamilyNotActiveError):
            revoke_secondary_guardian(
                family=self.family,
                child=self.child,
                relationship=self.secondary_relationship,
                actor=self.primary,
            )

        self.secondary_relationship.refresh_from_db()

        self.assertEqual(
            self.secondary_relationship.status,
            RelationshipStatus.ACTIVE,
        )

    def test_revocation_rolls_back_if_membership_update_fails(self):
        with patch.object(
            FamilyMembership,
            "save",
            side_effect=RuntimeError("membership removal failed"),
        ):
            with self.assertRaises(RuntimeError):
                revoke_secondary_guardian(
                    family=self.family,
                    child=self.child,
                    relationship=self.secondary_relationship,
                    actor=self.primary,
                )

        self.secondary_relationship.refresh_from_db()

        membership = FamilyMembership.objects.get(
            family=self.family,
            user=self.secondary,
        )

        self.assertEqual(
            self.secondary_relationship.status,
            RelationshipStatus.ACTIVE,
        )
        self.assertIsNone(
            self.secondary_relationship.revoked_by,
        )
        self.assertIsNone(
            self.secondary_relationship.revoked_at,
        )
        self.assertEqual(
            membership.status,
            MembershipStatus.ACTIVE,
        )

class TransferPrimaryGuardianTests(TestCase):
    PASSWORD = "StrongPass-8472!x"
    PIN = "482731"

    def setUp(self):
        self.primary = register_adult(
            email="transfer.primary@example.com",
            alias="transfer.primary",
            password=self.PASSWORD,
        )

        self.family = create_family(
            creator=self.primary,
            name="Familia Transfer",
        )

        self.child = create_child_in_family(
            family=self.family,
            actor=self.primary,
            alias="transfer.child",
            birth_date=date(2015, 6, 15),
            pin=self.PIN,
        )

        self.secondary = register_adult(
            email="transfer.secondary@example.com",
            alias="transfer.secondary",
            password=self.PASSWORD,
        )

        self.secondary_membership = FamilyMembership.objects.create(
            family=self.family,
            user=self.secondary,
            status=MembershipStatus.ACTIVE,
        )

        self.secondary_relationship = GuardianRelationship.objects.create(
            family=self.family,
            guardian=self.secondary,
            child=self.child,
            role=GuardianRole.SECONDARY,
            status=RelationshipStatus.ACTIVE,
            created_by=self.primary,
        )

        self.primary_relationship = GuardianRelationship.objects.get(
            family=self.family,
            guardian=self.primary,
            child=self.child,
            role=GuardianRole.PRIMARY,
            status=RelationshipStatus.ACTIVE,
        )

    def test_primary_can_transfer_role_to_active_secondary(self):
        new_primary = transfer_primary_guardian(
            family=self.family,
            child=self.child,
            target_relationship=self.secondary_relationship,
            actor=self.primary,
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
            new_primary.pk,
            self.secondary_relationship.pk,
        )

    def test_transfer_leaves_exactly_one_active_primary(self):
        transfer_primary_guardian(
            family=self.family,
            child=self.child,
            target_relationship=self.secondary_relationship,
            actor=self.primary,
        )

        active_primary_count = GuardianRelationship.objects.filter(
            family=self.family,
            child=self.child,
            role=GuardianRole.PRIMARY,
            status=RelationshipStatus.ACTIVE,
        ).count()

        active_relationship_count = GuardianRelationship.objects.filter(
            family=self.family,
            child=self.child,
            status=RelationshipStatus.ACTIVE,
        ).count()

        self.assertEqual(active_primary_count, 1)
        self.assertEqual(active_relationship_count, 2)

    def test_transfer_preserves_both_active_memberships(self):
        transfer_primary_guardian(
            family=self.family,
            child=self.child,
            target_relationship=self.secondary_relationship,
            actor=self.primary,
        )

        primary_membership = FamilyMembership.objects.get(
            family=self.family,
            user=self.primary,
        )

        self.secondary_membership.refresh_from_db()

        self.assertEqual(
            primary_membership.status,
            MembershipStatus.ACTIVE,
        )
        self.assertEqual(
            self.secondary_membership.status,
            MembershipStatus.ACTIVE,
        )

    def test_secondary_cannot_transfer_primary_role(self):
        with self.assertRaises(PrimaryGuardianRequiredError):
            transfer_primary_guardian(
                family=self.family,
                child=self.child,
                target_relationship=self.secondary_relationship,
                actor=self.secondary,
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

    def test_target_relationship_for_different_child_is_rejected(self):
        other_child = create_child_in_family(
            family=self.family,
            actor=self.primary,
            alias="transfer.other.child",
            birth_date=date(2016, 4, 20),
            pin=self.PIN,
        )

        other_relationship = GuardianRelationship.objects.create(
            family=self.family,
            guardian=self.secondary,
            child=other_child,
            role=GuardianRole.SECONDARY,
            status=RelationshipStatus.ACTIVE,
            created_by=self.primary,
        )

        with self.assertRaises(PrimaryTransferTargetNotEligibleError):
            transfer_primary_guardian(
                family=self.family,
                child=self.child,
                target_relationship=other_relationship,
                actor=self.primary,
            )

        self.primary_relationship.refresh_from_db()

        self.assertEqual(
            self.primary_relationship.role,
            GuardianRole.PRIMARY,
        )

    def test_revoked_secondary_cannot_become_primary(self):
        self.secondary_relationship.status = RelationshipStatus.REVOKED
        self.secondary_relationship.revoked_by = self.primary
        self.secondary_relationship.revoked_at = timezone.now()
        self.secondary_relationship.save(
            update_fields=[
                "status",
                "revoked_by",
                "revoked_at",
                "updated_at",
            ]
        )

        with self.assertRaises(PrimaryTransferTargetNotEligibleError):
            transfer_primary_guardian(
                family=self.family,
                child=self.child,
                target_relationship=self.secondary_relationship,
                actor=self.primary,
            )

        self.primary_relationship.refresh_from_db()

        self.assertEqual(
            self.primary_relationship.role,
            GuardianRole.PRIMARY,
        )

    def test_inactive_secondary_guardian_cannot_become_primary(self):
        self.secondary.is_active = False
        self.secondary.save(
            update_fields=[
                "is_active",
                "updated_at",
            ]
        )

        with self.assertRaises(PrimaryTransferTargetNotEligibleError):
            transfer_primary_guardian(
                family=self.family,
                child=self.child,
                target_relationship=self.secondary_relationship,
                actor=self.primary,
            )

        self.primary_relationship.refresh_from_db()

        self.assertEqual(
            self.primary_relationship.role,
            GuardianRole.PRIMARY,
        )

    def test_secondary_without_active_membership_cannot_become_primary(self):
        self.secondary_membership.status = MembershipStatus.REMOVED
        self.secondary_membership.save(
            update_fields=[
                "status",
                "updated_at",
            ]
        )

        with self.assertRaises(PrimaryTransferTargetNotEligibleError):
            transfer_primary_guardian(
                family=self.family,
                child=self.child,
                target_relationship=self.secondary_relationship,
                actor=self.primary,
            )

        self.primary_relationship.refresh_from_db()

        self.assertEqual(
            self.primary_relationship.role,
            GuardianRole.PRIMARY,
        )

    def test_archived_family_rejects_primary_transfer(self):
        self.family.status = FamilyStatus.ARCHIVED
        self.family.archived_by = self.primary
        self.family.archived_at = timezone.now()
        self.family.save(
            update_fields=[
                "status",
                "archived_by",
                "archived_at",
                "updated_at",
            ]
        )

        with self.assertRaises(FamilyNotActiveError):
            transfer_primary_guardian(
                family=self.family,
                child=self.child,
                target_relationship=self.secondary_relationship,
                actor=self.primary,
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

    def test_transfer_rolls_back_if_target_promotion_fails(self):
        original_save = GuardianRelationship.save

        def controlled_save(instance, *args, **kwargs):
            if instance.pk == self.secondary_relationship.pk:
                raise RuntimeError("target promotion failed")

            return original_save(instance, *args, **kwargs)

        with patch.object(
            GuardianRelationship,
            "save",
            new=controlled_save,
        ):
            with self.assertRaises(RuntimeError):
                transfer_primary_guardian(
                    family=self.family,
                    child=self.child,
                    target_relationship=self.secondary_relationship,
                    actor=self.primary,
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

        active_primary_count = GuardianRelationship.objects.filter(
            family=self.family,
            child=self.child,
            role=GuardianRole.PRIMARY,
            status=RelationshipStatus.ACTIVE,
        ).count()

        self.assertEqual(active_primary_count, 1)

class CreateGuardianInvitationTests(TestCase):
    PASSWORD = "StrongPass-8472!x"
    PIN = "482731"

    def setUp(self):
        self.primary = register_adult(
            email="invitation.primary@example.com",
            alias="invitation.primary",
            password=self.PASSWORD,
        )

        self.family = create_family(
            creator=self.primary,
            name="Familia Invitations",
        )

        self.child = create_child_in_family(
            family=self.family,
            actor=self.primary,
            alias="invitation.child",
            birth_date=date(2015, 6, 15),
            pin=self.PIN,
        )

        self.invitee = register_adult(
            email="invitation.invitee@example.com",
            alias="invitation.invitee",
            password=self.PASSWORD,
        )

    def test_primary_can_create_guardian_invitation(self):
        invitation = create_guardian_invitation(
            family=self.family,
            child=self.child,
            actor=self.primary,
            invitee_email=self.invitee.email,
        )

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

    def test_invitation_expires_seven_days_after_creation(self):
        before = timezone.now()

        invitation = create_guardian_invitation(
            family=self.family,
            child=self.child,
            actor=self.primary,
            invitee_email=self.invitee.email,
        )

        after = timezone.now()

        self.assertGreaterEqual(
            invitation.expires_at,
            before + timedelta(days=7),
        )
        self.assertLessEqual(
            invitation.expires_at,
            after + timedelta(days=7),
        )

    def test_invitee_email_is_trimmed_and_case_insensitive(self):
        invitation = create_guardian_invitation(
            family=self.family,
            child=self.child,
            actor=self.primary,
            invitee_email="   INVITATION.INVITEE@EXAMPLE.COM   ",
        )

        self.assertEqual(
            invitation.invitee,
            self.invitee,
        )

    def test_secondary_guardian_cannot_create_invitation(self):
        secondary = register_adult(
            email="invitation.secondary@example.com",
            alias="invitation.secondary",
            password=self.PASSWORD,
        )

        FamilyMembership.objects.create(
            family=self.family,
            user=secondary,
            status=MembershipStatus.ACTIVE,
        )

        GuardianRelationship.objects.create(
            family=self.family,
            guardian=secondary,
            child=self.child,
            role=GuardianRole.SECONDARY,
            status=RelationshipStatus.ACTIVE,
            created_by=self.primary,
        )

        with self.assertRaises(PrimaryGuardianRequiredError):
            create_guardian_invitation(
                family=self.family,
                child=self.child,
                actor=secondary,
                invitee_email=self.invitee.email,
            )

        self.assertEqual(
            GuardianInvitation.objects.count(),
            0,
        )

    def test_adult_without_membership_cannot_create_invitation(self):
        outsider = register_adult(
            email="invitation.outsider@example.com",
            alias="invitation.outsider",
            password=self.PASSWORD,
        )

        with self.assertRaises(FamilyAccessDeniedError):
            create_guardian_invitation(
                family=self.family,
                child=self.child,
                actor=outsider,
                invitee_email=self.invitee.email,
            )

        self.assertEqual(
            GuardianInvitation.objects.count(),
            0,
        )

    def test_nonexistent_email_is_not_eligible(self):
        with self.assertRaises(GuardianInvitationEligibilityError):
            create_guardian_invitation(
                family=self.family,
                child=self.child,
                actor=self.primary,
                invitee_email="does.not.exist@example.com",
            )

        self.assertEqual(
            GuardianInvitation.objects.count(),
            0,
        )

    def test_inactive_adult_is_not_eligible(self):
        self.invitee.is_active = False
        self.invitee.save(
            update_fields=[
                "is_active",
                "updated_at",
            ]
        )

        with self.assertRaises(GuardianInvitationEligibilityError):
            create_guardian_invitation(
                family=self.family,
                child=self.child,
                actor=self.primary,
                invitee_email=self.invitee.email,
            )

        self.assertEqual(
            GuardianInvitation.objects.count(),
            0,
        )

    def test_primary_cannot_invite_self(self):
        with self.assertRaises(GuardianInvitationEligibilityError):
            create_guardian_invitation(
                family=self.family,
                child=self.child,
                actor=self.primary,
                invitee_email=self.primary.email,
            )

        self.assertEqual(
            GuardianInvitation.objects.count(),
            0,
        )

    def test_existing_active_guardian_is_not_eligible(self):
        FamilyMembership.objects.create(
            family=self.family,
            user=self.invitee,
            status=MembershipStatus.ACTIVE,
        )

        GuardianRelationship.objects.create(
            family=self.family,
            guardian=self.invitee,
            child=self.child,
            role=GuardianRole.SECONDARY,
            status=RelationshipStatus.ACTIVE,
            created_by=self.primary,
        )

        with self.assertRaises(GuardianInvitationEligibilityError):
            create_guardian_invitation(
                family=self.family,
                child=self.child,
                actor=self.primary,
                invitee_email=self.invitee.email,
            )

        self.assertEqual(
            GuardianInvitation.objects.count(),
            0,
        )

    def test_duplicate_pending_invitation_is_rejected(self):
        first_invitation = create_guardian_invitation(
            family=self.family,
            child=self.child,
            actor=self.primary,
            invitee_email=self.invitee.email,
        )

        with self.assertRaises(GuardianInvitationAlreadyPendingError):
            create_guardian_invitation(
                family=self.family,
                child=self.child,
                actor=self.primary,
                invitee_email=self.invitee.email,
            )

        first_invitation.refresh_from_db()

        self.assertEqual(
            first_invitation.status,
            InvitationStatus.PENDING,
        )

        self.assertEqual(
            GuardianInvitation.objects.filter(
                family=self.family,
                child=self.child,
                invitee=self.invitee,
                status=InvitationStatus.PENDING,
            ).count(),
            1,
        )

    def test_expired_pending_invitation_allows_new_invitation(self):
        expired = GuardianInvitation.objects.create(
            family=self.family,
            child=self.child,
            invited_by=self.primary,
            invitee=self.invitee,
            status=InvitationStatus.PENDING,
            expires_at=timezone.now() - timedelta(seconds=1),
        )

        new_invitation = create_guardian_invitation(
            family=self.family,
            child=self.child,
            actor=self.primary,
            invitee_email=self.invitee.email,
        )

        expired.refresh_from_db()

        self.assertEqual(
            expired.status,
            InvitationStatus.EXPIRED,
        )
        self.assertIsNotNone(
            expired.resolved_at,
        )

        self.assertEqual(
            new_invitation.status,
            InvitationStatus.PENDING,
        )

        self.assertNotEqual(
            expired.pk,
            new_invitation.pk,
        )

        self.assertEqual(
            GuardianInvitation.objects.filter(
                family=self.family,
                child=self.child,
                invitee=self.invitee,
                status=InvitationStatus.PENDING,
            ).count(),
            1,
        )

    def test_archived_family_rejects_guardian_invitation(self):
        self.family.status = FamilyStatus.ARCHIVED
        self.family.archived_by = self.primary
        self.family.archived_at = timezone.now()
        self.family.save(
            update_fields=[
                "status",
                "archived_by",
                "archived_at",
                "updated_at",
            ]
        )

        with self.assertRaises(FamilyNotActiveError):
            create_guardian_invitation(
                family=self.family,
                child=self.child,
                actor=self.primary,
                invitee_email=self.invitee.email,
            )

        self.assertEqual(
            GuardianInvitation.objects.count(),
            0,
        )
    def test_family_member_without_guardianship_cannot_create_invitation(self):
        member = register_adult(
            email="invitation.member.no.guardianship@example.com",
            alias="invite.member.no.guardian",
            password=self.PASSWORD,
        )

        FamilyMembership.objects.create(
            family=self.family,
            user=member,
            status=MembershipStatus.ACTIVE,
        )

        with self.assertRaises(PrimaryGuardianRequiredError):
            create_guardian_invitation(
                family=self.family,
                child=self.child,
                actor=member,
                invitee_email=self.invitee.email,
            )

class AcceptGuardianInvitationTests(TestCase):
    PASSWORD = "StrongPass-8472!x"
    PIN = "482731"

    def setUp(self):
        self.primary = register_adult(
            email="accept.primary@example.com",
            alias="accept.primary",
            password=self.PASSWORD,
        )

        self.family = create_family(
            creator=self.primary,
            name="Familia Accept",
        )

        self.child = create_child_in_family(
            family=self.family,
            actor=self.primary,
            alias="accept.child",
            birth_date=date(2015, 6, 15),
            pin=self.PIN,
        )

        self.invitee = register_adult(
            email="accept.invitee@example.com",
            alias="accept.invitee",
            password=self.PASSWORD,
        )

    def _create_invitation(self):
        return create_guardian_invitation(
            family=self.family,
            child=self.child,
            actor=self.primary,
            invitee_email=self.invitee.email,
        )

    def test_invitee_can_accept_pending_invitation(self):
        invitation = self._create_invitation()

        relationship = accept_guardian_invitation(
            invitation=invitation,
            actor=self.invitee,
        )

        invitation.refresh_from_db()

        self.assertEqual(
            invitation.status,
            InvitationStatus.ACCEPTED,
        )
        self.assertIsNotNone(
            invitation.resolved_at,
        )

        self.assertEqual(
            relationship.guardian,
            self.invitee,
        )
        self.assertEqual(
            relationship.child,
            self.child,
        )
        self.assertEqual(
            relationship.role,
            GuardianRole.SECONDARY,
        )
        self.assertEqual(
            relationship.status,
            RelationshipStatus.ACTIVE,
        )
        self.assertEqual(
            relationship.created_by,
            self.primary,
        )

    def test_accept_creates_active_membership_when_none_exists(self):
        invitation = self._create_invitation()

        self.assertFalse(
            FamilyMembership.objects.filter(
                family=self.family,
                user=self.invitee,
            ).exists()
        )

        accept_guardian_invitation(
            invitation=invitation,
            actor=self.invitee,
        )

        membership = FamilyMembership.objects.get(
            family=self.family,
            user=self.invitee,
        )

        self.assertEqual(
            membership.status,
            MembershipStatus.ACTIVE,
        )

    def test_accept_reactivates_removed_membership(self):
        membership = FamilyMembership.objects.create(
            family=self.family,
            user=self.invitee,
            status=MembershipStatus.REMOVED,
        )

        invitation = self._create_invitation()

        accept_guardian_invitation(
            invitation=invitation,
            actor=self.invitee,
        )

        membership.refresh_from_db()

        self.assertEqual(
            membership.status,
            MembershipStatus.ACTIVE,
        )

        self.assertEqual(
            FamilyMembership.objects.filter(
                family=self.family,
                user=self.invitee,
            ).count(),
            1,
        )

    def test_accept_preserves_existing_active_membership(self):
        membership = FamilyMembership.objects.create(
            family=self.family,
            user=self.invitee,
            status=MembershipStatus.ACTIVE,
        )

        invitation = self._create_invitation()

        accept_guardian_invitation(
            invitation=invitation,
            actor=self.invitee,
        )

        membership.refresh_from_db()

        self.assertEqual(
            membership.status,
            MembershipStatus.ACTIVE,
        )

        self.assertEqual(
            FamilyMembership.objects.filter(
                family=self.family,
                user=self.invitee,
            ).count(),
            1,
        )

    def test_wrong_recipient_cannot_accept_invitation(self):
        invitation = self._create_invitation()

        other_adult = register_adult(
            email="accept.other@example.com",
            alias="accept.other",
            password=self.PASSWORD,
        )

        with self.assertRaises(
            GuardianInvitationRecipientRequiredError
        ):
            accept_guardian_invitation(
                invitation=invitation,
                actor=other_adult,
            )

        invitation.refresh_from_db()

        self.assertEqual(
            invitation.status,
            InvitationStatus.PENDING,
        )

        self.assertFalse(
            GuardianRelationship.objects.filter(
                family=self.family,
                guardian=other_adult,
                child=self.child,
                status=RelationshipStatus.ACTIVE,
            ).exists()
        )

    def test_expired_invitation_is_persisted_as_expired(self):
        invitation = self._create_invitation()

        invitation.expires_at = timezone.now() - timedelta(seconds=1)
        invitation.save(
            update_fields=[
                "expires_at",
                "updated_at",
            ]
        )

        with self.assertRaises(GuardianInvitationExpiredError):
            accept_guardian_invitation(
                invitation=invitation,
                actor=self.invitee,
            )

        invitation.refresh_from_db()

        self.assertEqual(
            invitation.status,
            InvitationStatus.EXPIRED,
        )
        self.assertIsNotNone(
            invitation.resolved_at,
        )

        self.assertFalse(
            FamilyMembership.objects.filter(
                family=self.family,
                user=self.invitee,
            ).exists()
        )

        self.assertFalse(
            GuardianRelationship.objects.filter(
                family=self.family,
                guardian=self.invitee,
                child=self.child,
            ).exists()
        )

    def test_accepted_invitation_cannot_be_accepted_again(self):
        invitation = self._create_invitation()

        accept_guardian_invitation(
            invitation=invitation,
            actor=self.invitee,
        )

        with self.assertRaises(GuardianInvitationNotPendingError):
            accept_guardian_invitation(
                invitation=invitation,
                actor=self.invitee,
            )

        self.assertEqual(
            GuardianRelationship.objects.filter(
                family=self.family,
                guardian=self.invitee,
                child=self.child,
                status=RelationshipStatus.ACTIVE,
            ).count(),
            1,
        )

    def test_archived_family_blocks_invitation_acceptance(self):
        invitation = self._create_invitation()

        self.family.status = FamilyStatus.ARCHIVED
        self.family.archived_by = self.primary
        self.family.archived_at = timezone.now()
        self.family.save(
            update_fields=[
                "status",
                "archived_by",
                "archived_at",
                "updated_at",
            ]
        )

        with self.assertRaises(
            GuardianInvitationAcceptanceConflictError
        ):
            accept_guardian_invitation(
                invitation=invitation,
                actor=self.invitee,
            )

        invitation.refresh_from_db()

        self.assertEqual(
            invitation.status,
            InvitationStatus.PENDING,
        )

        self.assertFalse(
            FamilyMembership.objects.filter(
                family=self.family,
                user=self.invitee,
            ).exists()
        )

    def test_missing_active_child_membership_blocks_acceptance(self):
        invitation = self._create_invitation()

        child_membership = FamilyMembership.objects.get(
            family=self.family,
            user=self.child,
        )

        child_membership.status = MembershipStatus.REMOVED
        child_membership.save(
            update_fields=[
                "status",
                "updated_at",
            ]
        )

        with self.assertRaises(
            GuardianInvitationAcceptanceConflictError
        ):
            accept_guardian_invitation(
                invitation=invitation,
                actor=self.invitee,
            )

        invitation.refresh_from_db()

        self.assertEqual(
            invitation.status,
            InvitationStatus.PENDING,
        )

    def test_missing_active_primary_blocks_acceptance(self):
        invitation = self._create_invitation()

        primary_relationship = GuardianRelationship.objects.get(
            family=self.family,
            guardian=self.primary,
            child=self.child,
            role=GuardianRole.PRIMARY,
            status=RelationshipStatus.ACTIVE,
        )

        primary_relationship.status = RelationshipStatus.REVOKED
        primary_relationship.revoked_by = self.primary
        primary_relationship.revoked_at = timezone.now()
        primary_relationship.save(
            update_fields=[
                "status",
                "revoked_by",
                "revoked_at",
                "updated_at",
            ]
        )

        with self.assertRaises(
            GuardianInvitationAcceptanceConflictError
        ):
            accept_guardian_invitation(
                invitation=invitation,
                actor=self.invitee,
            )

        invitation.refresh_from_db()

        self.assertEqual(
            invitation.status,
            InvitationStatus.PENDING,
        )

    def test_acceptance_rolls_back_if_secondary_creation_fails(self):
        invitation = self._create_invitation()

        with patch.object(
            GuardianRelationship,
            "save",
            side_effect=RuntimeError("secondary creation failed"),
        ):
            with self.assertRaises(RuntimeError):
                accept_guardian_invitation(
                    invitation=invitation,
                    actor=self.invitee,
                )

        invitation.refresh_from_db()

        self.assertEqual(
            invitation.status,
            InvitationStatus.PENDING,
        )
        self.assertIsNone(
            invitation.resolved_at,
        )

        self.assertFalse(
            FamilyMembership.objects.filter(
                family=self.family,
                user=self.invitee,
            ).exists()
        )

        self.assertFalse(
            GuardianRelationship.objects.filter(
                family=self.family,
                guardian=self.invitee,
                child=self.child,
            ).exists()
        )

    def test_acceptance_rolls_back_if_invitation_resolution_fails(self):
        invitation = self._create_invitation()

        with patch.object(
            GuardianInvitation,
            "save",
            side_effect=RuntimeError("invitation resolution failed"),
        ):
            with self.assertRaises(RuntimeError):
                accept_guardian_invitation(
                    invitation=invitation,
                    actor=self.invitee,
                )

        invitation.refresh_from_db()

        self.assertEqual(
            invitation.status,
            InvitationStatus.PENDING,
        )
        self.assertIsNone(
            invitation.resolved_at,
        )

        self.assertFalse(
            FamilyMembership.objects.filter(
                family=self.family,
                user=self.invitee,
            ).exists()
        )

        self.assertFalse(
            GuardianRelationship.objects.filter(
                family=self.family,
                guardian=self.invitee,
                child=self.child,
            ).exists()
        )
    def test_accepted_invitation_remains_accepted_after_guardian_is_revoked(
        self,
    ):
        invitation = create_guardian_invitation(
            family=self.family,
            child=self.child,
            actor=self.primary,
            invitee_email=self.invitee.email,
        )

        relationship = accept_guardian_invitation(
            invitation=invitation,
            actor=self.invitee,
        )

        _add_continuity_replacement(
            family=self.family, child=self.child, creator=self.primary,
            label="accepted_invitation",
        )

        revoke_secondary_guardian(
            family=self.family,
            child=self.child,
            actor=self.primary,
            relationship=relationship,
        )

        invitation.refresh_from_db()
        relationship.refresh_from_db()

        self.assertEqual(
            invitation.status,
            InvitationStatus.ACCEPTED,
        )
        self.assertIsNotNone(
            invitation.resolved_at,
        )

        self.assertEqual(
            relationship.status,
            RelationshipStatus.REVOKED,
        )

class ResolveGuardianInvitationTests(TestCase):
    PASSWORD = "StrongPass-8472!x"
    PIN = "482731"

    def setUp(self):
        self.primary = register_adult(
            email="resolve.primary@example.com",
            alias="resolve.primary",
            password=self.PASSWORD,
        )

        self.family = create_family(
            creator=self.primary,
            name="Familia Resolve",
        )

        self.child = create_child_in_family(
            family=self.family,
            actor=self.primary,
            alias="resolve.child",
            birth_date=date(2015, 6, 15),
            pin=self.PIN,
        )

        self.invitee = register_adult(
            email="resolve.invitee@example.com",
            alias="resolve.invitee",
            password=self.PASSWORD,
        )

    def _create_invitation(self):
        return create_guardian_invitation(
            family=self.family,
            child=self.child,
            actor=self.primary,
            invitee_email=self.invitee.email,
        )

    def test_invitee_can_reject_pending_invitation(self):
        invitation = self._create_invitation()

        resolved = reject_guardian_invitation(
            invitation=invitation,
            actor=self.invitee,
        )

        invitation.refresh_from_db()

        self.assertEqual(
            resolved.pk,
            invitation.pk,
        )
        self.assertEqual(
            invitation.status,
            InvitationStatus.REJECTED,
        )
        self.assertIsNotNone(
            invitation.resolved_at,
        )

        self.assertFalse(
            FamilyMembership.objects.filter(
                family=self.family,
                user=self.invitee,
            ).exists()
        )

        self.assertFalse(
            GuardianRelationship.objects.filter(
                family=self.family,
                guardian=self.invitee,
                child=self.child,
            ).exists()
        )

    def test_wrong_recipient_cannot_reject_invitation(self):
        invitation = self._create_invitation()

        other_adult = register_adult(
            email="resolve.other@example.com",
            alias="resolve.other",
            password=self.PASSWORD,
        )

        with self.assertRaises(
            GuardianInvitationRecipientRequiredError
        ):
            reject_guardian_invitation(
                invitation=invitation,
                actor=other_adult,
            )

        invitation.refresh_from_db()

        self.assertEqual(
            invitation.status,
            InvitationStatus.PENDING,
        )
        self.assertIsNone(
            invitation.resolved_at,
        )

    def test_reject_persists_expired_invitation(self):
        invitation = self._create_invitation()

        invitation.expires_at = timezone.now() - timedelta(seconds=1)
        invitation.save(
            update_fields=[
                "expires_at",
                "updated_at",
            ]
        )

        with self.assertRaises(GuardianInvitationExpiredError):
            reject_guardian_invitation(
                invitation=invitation,
                actor=self.invitee,
            )

        invitation.refresh_from_db()

        self.assertEqual(
            invitation.status,
            InvitationStatus.EXPIRED,
        )
        self.assertIsNotNone(
            invitation.resolved_at,
        )

    def test_rejected_invitation_cannot_be_rejected_again(self):
        invitation = self._create_invitation()

        reject_guardian_invitation(
            invitation=invitation,
            actor=self.invitee,
        )

        with self.assertRaises(GuardianInvitationNotPendingError):
            reject_guardian_invitation(
                invitation=invitation,
                actor=self.invitee,
            )

    def test_archived_family_blocks_invitation_rejection(self):
        invitation = self._create_invitation()

        self.family.status = FamilyStatus.ARCHIVED
        self.family.archived_by = self.primary
        self.family.archived_at = timezone.now()
        self.family.save(
            update_fields=[
                "status",
                "archived_by",
                "archived_at",
                "updated_at",
            ]
        )

        with self.assertRaises(
            GuardianInvitationAcceptanceConflictError
        ):
            reject_guardian_invitation(
                invitation=invitation,
                actor=self.invitee,
            )

        invitation.refresh_from_db()

        self.assertEqual(
            invitation.status,
            InvitationStatus.PENDING,
        )

    def test_current_primary_can_cancel_pending_invitation(self):
        invitation = self._create_invitation()

        resolved = cancel_guardian_invitation(
            invitation=invitation,
            actor=self.primary,
        )

        invitation.refresh_from_db()

        self.assertEqual(
            resolved.pk,
            invitation.pk,
        )
        self.assertEqual(
            invitation.status,
            InvitationStatus.CANCELLED,
        )
        self.assertIsNotNone(
            invitation.resolved_at,
        )

    def test_primary_authority_follows_current_relationship_not_invited_by(self):
        invitation = self._create_invitation()

        new_primary = register_adult(
            email="resolve.new.primary@example.com",
            alias="resolve.new.primary",
            password=self.PASSWORD,
        )

        FamilyMembership.objects.create(
            family=self.family,
            user=new_primary,
            status=MembershipStatus.ACTIVE,
        )

        target_relationship = GuardianRelationship.objects.create(
            family=self.family,
            guardian=new_primary,
            child=self.child,
            role=GuardianRole.SECONDARY,
            status=RelationshipStatus.ACTIVE,
            created_by=self.primary,
        )

        transfer_primary_guardian(
            family=self.family,
            child=self.child,
            target_relationship=target_relationship,
            actor=self.primary,
        )

        invitation.refresh_from_db()

        self.assertEqual(
            invitation.invited_by,
            self.primary,
        )

        with self.assertRaises(PrimaryGuardianRequiredError):
            cancel_guardian_invitation(
                invitation=invitation,
                actor=self.primary,
            )

        invitation.refresh_from_db()

        self.assertEqual(
            invitation.status,
            InvitationStatus.PENDING,
        )

        cancel_guardian_invitation(
            invitation=invitation,
            actor=new_primary,
        )

        invitation.refresh_from_db()

        self.assertEqual(
            invitation.status,
            InvitationStatus.CANCELLED,
        )

    def test_adult_without_membership_cannot_cancel_invitation(self):
        invitation = self._create_invitation()

        outsider = register_adult(
            email="resolve.cancel.outsider@example.com",
            alias="resolve.cancel.outsider",
            password=self.PASSWORD,
        )

        with self.assertRaises(FamilyAccessDeniedError):
            cancel_guardian_invitation(
                invitation=invitation,
                actor=outsider,
            )

        invitation.refresh_from_db()

        self.assertEqual(
            invitation.status,
            InvitationStatus.PENDING,
        )

    def test_cancel_persists_expired_invitation(self):
        invitation = self._create_invitation()

        invitation.expires_at = timezone.now() - timedelta(seconds=1)
        invitation.save(
            update_fields=[
                "expires_at",
                "updated_at",
            ]
        )

        with self.assertRaises(GuardianInvitationExpiredError):
            cancel_guardian_invitation(
                invitation=invitation,
                actor=self.primary,
            )

        invitation.refresh_from_db()

        self.assertEqual(
            invitation.status,
            InvitationStatus.EXPIRED,
        )
        self.assertIsNotNone(
            invitation.resolved_at,
        )

    def test_cancelled_invitation_cannot_be_cancelled_again(self):
        invitation = self._create_invitation()

        cancel_guardian_invitation(
            invitation=invitation,
            actor=self.primary,
        )

        with self.assertRaises(GuardianInvitationNotPendingError):
            cancel_guardian_invitation(
                invitation=invitation,
                actor=self.primary,
            )

    def test_archived_family_blocks_invitation_cancellation(self):
        invitation = self._create_invitation()

        self.family.status = FamilyStatus.ARCHIVED
        self.family.archived_by = self.primary
        self.family.archived_at = timezone.now()
        self.family.save(
            update_fields=[
                "status",
                "archived_by",
                "archived_at",
                "updated_at",
            ]
        )

        with self.assertRaises(
            GuardianInvitationAcceptanceConflictError
        ):
            cancel_guardian_invitation(
                invitation=invitation,
                actor=self.primary,
            )

        invitation.refresh_from_db()

        self.assertEqual(
            invitation.status,
            InvitationStatus.PENDING,
        )

class AdditionalFamilyMatrixTests(TestCase):
    PASSWORD = "StrongPass-8472!x"

    def setUp(self):
        self.adult = register_adult(
            email="matrix.family@example.com",
            alias="matrix.family",
            password=self.PASSWORD,
        )

    def test_duplicate_family_names_are_allowed(self):
        first = create_family(
            creator=self.adult,
            name="Familia Repetida",
        )

        second = create_family(
            creator=self.adult,
            name="Familia Repetida",
        )

        self.assertNotEqual(
            first.id,
            second.id,
        )

        self.assertEqual(
            first.name,
            second.name,
        )

    def test_adult_can_create_and_belong_to_multiple_families(self):
        first = create_family(
            creator=self.adult,
            name="Familia Uno",
        )

        second = create_family(
            creator=self.adult,
            name="Familia Dos",
        )

        memberships = FamilyMembership.objects.filter(
            user=self.adult,
            status=MembershipStatus.ACTIVE,
        )

        self.assertEqual(
            memberships.count(),
            2,
        )

        self.assertSetEqual(
            set(
                memberships.values_list(
                    "family_id",
                    flat=True,
                )
            ),
            {
                first.id,
                second.id,
            },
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
