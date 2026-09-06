from datetime import date, timedelta

from django.db import IntegrityError, transaction
from django.test import TestCase
from django.utils import timezone

from modules.accounts.services import register_adult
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
    create_child_in_family,
    create_family,
    create_guardian_invitation,
)


class FamilyConstraintTests(TestCase):
    PASSWORD = "StrongPass-8472!x"

    def setUp(self):
        self.adult = register_adult(
            email="constraints.family@example.com",
            alias="constraints.family",
            password=self.PASSWORD,
        )

    def test_active_family_cannot_have_archive_metadata(self):
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Family.objects.create(
                    name="Family ACTIVE inválida",
                    status=FamilyStatus.ACTIVE,
                    created_by=self.adult,
                    archived_at=timezone.now(),
                )

    def test_archived_family_requires_archived_by(self):
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Family.objects.create(
                    name="Family ARCHIVED inválida",
                    status=FamilyStatus.ARCHIVED,
                    created_by=self.adult,
                    archived_at=timezone.now(),
                    archived_by=None,
                )


class FamilyMembershipConstraintTests(TestCase):
    PASSWORD = "StrongPass-8472!x"

    def setUp(self):
        self.adult = register_adult(
            email="constraints.membership@example.com",
            alias="constraints.membership",
            password=self.PASSWORD,
        )

        self.family = create_family(
            creator=self.adult,
            name="Family Membership Constraint",
        )

    def test_family_user_membership_is_unique(self):
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                FamilyMembership.objects.create(
                    family=self.family,
                    user=self.adult,
                    status=MembershipStatus.ACTIVE,
                )


class GuardianRelationshipConstraintTests(TestCase):
    PASSWORD = "StrongPass-8472!x"
    PIN = "482731"

    def setUp(self):
        self.primary = register_adult(
            email="constraints.primary@example.com",
            alias="constraints.primary",
            password=self.PASSWORD,
        )

        self.secondary_one = register_adult(
            email="constraints.secondary.one@example.com",
            alias="constraints.secondary.one",
            password=self.PASSWORD,
        )

        self.secondary_two = register_adult(
            email="constraints.secondary.two@example.com",
            alias="constraints.secondary.two",
            password=self.PASSWORD,
        )

        self.family = create_family(
            creator=self.primary,
            name="Family Guardian Constraints",
        )

        self.child = create_child_in_family(
            family=self.family,
            actor=self.primary,
            alias="constraints.child",
            birth_date=date(2015, 6, 15),
            pin=self.PIN,
        )

        FamilyMembership.objects.create(
            family=self.family,
            user=self.secondary_one,
            status=MembershipStatus.ACTIVE,
        )

        FamilyMembership.objects.create(
            family=self.family,
            user=self.secondary_two,
            status=MembershipStatus.ACTIVE,
        )

    def test_active_guardian_relationship_is_unique(self):
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                GuardianRelationship.objects.create(
                    family=self.family,
                    guardian=self.primary,
                    child=self.child,
                    role=GuardianRole.SECONDARY,
                    status=RelationshipStatus.ACTIVE,
                    created_by=self.primary,
                )

    def test_only_one_active_primary_is_allowed(self):
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                GuardianRelationship.objects.create(
                    family=self.family,
                    guardian=self.secondary_one,
                    child=self.child,
                    role=GuardianRole.PRIMARY,
                    status=RelationshipStatus.ACTIVE,
                    created_by=self.primary,
                )

    def test_multiple_active_secondaries_are_allowed(self):
        GuardianRelationship.objects.create(
            family=self.family,
            guardian=self.secondary_one,
            child=self.child,
            role=GuardianRole.SECONDARY,
            status=RelationshipStatus.ACTIVE,
            created_by=self.primary,
        )

        GuardianRelationship.objects.create(
            family=self.family,
            guardian=self.secondary_two,
            child=self.child,
            role=GuardianRole.SECONDARY,
            status=RelationshipStatus.ACTIVE,
            created_by=self.primary,
        )

        count = GuardianRelationship.objects.filter(
            family=self.family,
            child=self.child,
            role=GuardianRole.SECONDARY,
            status=RelationshipStatus.ACTIVE,
        ).count()

        self.assertEqual(count, 2)

    def test_active_relationship_cannot_have_revocation_metadata(self):
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                GuardianRelationship.objects.create(
                    family=self.family,
                    guardian=self.secondary_one,
                    child=self.child,
                    role=GuardianRole.SECONDARY,
                    status=RelationshipStatus.ACTIVE,
                    created_by=self.primary,
                    revoked_by=self.primary,
                    revoked_at=timezone.now(),
                )

    def test_revoked_relationship_requires_revocation_metadata(self):
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                GuardianRelationship.objects.create(
                    family=self.family,
                    guardian=self.secondary_one,
                    child=self.child,
                    role=GuardianRole.SECONDARY,
                    status=RelationshipStatus.REVOKED,
                    created_by=self.primary,
                )


class GuardianInvitationConstraintTests(TestCase):
    PASSWORD = "StrongPass-8472!x"
    PIN = "482731"

    def setUp(self):
        self.primary = register_adult(
            email="constraints.invite.primary@example.com",
            alias="constraints.invite.primary",
            password=self.PASSWORD,
        )

        self.invitee_one = register_adult(
            email="constraints.invitee.one@example.com",
            alias="constraints.invitee.one",
            password=self.PASSWORD,
        )

        self.invitee_two = register_adult(
            email="constraints.invitee.two@example.com",
            alias="constraints.invitee.two",
            password=self.PASSWORD,
        )

        self.family = create_family(
            creator=self.primary,
            name="Family Invitation Constraints",
        )

        self.child = create_child_in_family(
            family=self.family,
            actor=self.primary,
            alias="constraints.invitation.child",
            birth_date=date(2015, 6, 15),
            pin=self.PIN,
        )

    def test_pending_invitation_is_unique_per_family_child_invitee(self):
        create_guardian_invitation(
            family=self.family,
            child=self.child,
            actor=self.primary,
            invitee_email=self.invitee_one.email,
        )

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                GuardianInvitation.objects.create(
                    family=self.family,
                    child=self.child,
                    invited_by=self.primary,
                    invitee=self.invitee_one,
                    status=InvitationStatus.PENDING,
                    expires_at=(
                        timezone.now()
                        + timedelta(days=7)
                    ),
                )

    def test_invited_by_and_invitee_must_be_different(self):
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                GuardianInvitation.objects.create(
                    family=self.family,
                    child=self.child,
                    invited_by=self.primary,
                    invitee=self.primary,
                    status=InvitationStatus.PENDING,
                    expires_at=(
                        timezone.now()
                        + timedelta(days=7)
                    ),
                )

    def test_pending_invitation_cannot_have_resolved_at(self):
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                GuardianInvitation.objects.create(
                    family=self.family,
                    child=self.child,
                    invited_by=self.primary,
                    invitee=self.invitee_one,
                    status=InvitationStatus.PENDING,
                    expires_at=(
                        timezone.now()
                        + timedelta(days=7)
                    ),
                    resolved_at=timezone.now(),
                )

    def test_resolved_invitation_requires_resolved_at(self):
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                GuardianInvitation.objects.create(
                    family=self.family,
                    child=self.child,
                    invited_by=self.primary,
                    invitee=self.invitee_two,
                    status=InvitationStatus.REJECTED,
                    expires_at=(
                        timezone.now()
                        + timedelta(days=7)
                    ),
                    resolved_at=None,
                )