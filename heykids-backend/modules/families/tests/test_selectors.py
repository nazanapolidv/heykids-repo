from datetime import date, timedelta

from django.test import TestCase
from django.utils import timezone

from modules.accounts.services import register_adult, register_child
from modules.families.models import (
    FamilyMembership,
    FamilyStatus,
    GuardianRelationship,
    GuardianRole,
    MembershipStatus,
    RelationshipStatus,
    GuardianInvitation,
    InvitationStatus,
)
from modules.families.selectors import (
    get_child_for_guardian,
    get_family_for_active_member,
    get_received_guardian_invitation,
    get_guardian_invitation_for_active_member,
    is_current_primary_guardian,
    list_children_for_guardian,
    list_families_for_adult,
    list_guardians_for_child,
    list_pending_guardian_invitations_for_child,
    list_received_pending_guardian_invitations,
)
from modules.families.services import (
    create_child_in_family,
    create_family,
    create_guardian_invitation,
)


class FamilySelectorTests(TestCase):
    PASSWORD = "StrongPass-8472!x"

    def setUp(self):
        self.adult = register_adult(
            email="selector.adult@example.com",
            alias="selector.adult",
            password=self.PASSWORD,
        )

        self.family = create_family(
            creator=self.adult,
            name="Familia Selector",
        )

    def test_list_families_returns_active_families_for_member(self):
        families = list(
            list_families_for_adult(
                user=self.adult,
            )
        )

        self.assertEqual(
            families,
            [self.family],
        )

    def test_list_families_excludes_archived_by_default(self):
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

        families = list(
            list_families_for_adult(
                user=self.adult,
            )
        )

        self.assertEqual(
            families,
            [],
        )

    def test_list_families_can_include_archived(self):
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

        families = list(
            list_families_for_adult(
                user=self.adult,
                include_archived=True,
            )
        )

        self.assertEqual(
            families,
            [self.family],
        )

    def test_removed_membership_excludes_family(self):
        membership = FamilyMembership.objects.get(
            family=self.family,
            user=self.adult,
        )

        membership.status = MembershipStatus.REMOVED
        membership.save(
            update_fields=[
                "status",
                "updated_at",
            ]
        )

        families = list(
            list_families_for_adult(
                user=self.adult,
            )
        )

        self.assertEqual(
            families,
            [],
        )

    def test_inactive_adult_receives_no_families(self):
        self.adult.is_active = False
        self.adult.save(
            update_fields=[
                "is_active",
                "updated_at",
            ]
        )

        families = list(
            list_families_for_adult(
                user=self.adult,
            )
        )

        self.assertEqual(
            families,
            [],
        )

    def test_get_family_returns_family_for_active_member(self):
        family = get_family_for_active_member(
            family_id=self.family.pk,
            user=self.adult,
        )

        self.assertEqual(
            family,
            self.family,
        )

    def test_get_family_returns_none_for_non_member(self):
        outsider = register_adult(
            email="selector.outsider@example.com",
            alias="selector.outsider",
            password=self.PASSWORD,
        )

        family = get_family_for_active_member(
            family_id=self.family.pk,
            user=outsider,
        )

        self.assertIsNone(family)

    def test_get_family_returns_none_for_removed_membership(self):
        membership = FamilyMembership.objects.get(
            family=self.family,
            user=self.adult,
        )

        membership.status = MembershipStatus.REMOVED
        membership.save(
            update_fields=[
                "status",
                "updated_at",
            ]
        )

        family = get_family_for_active_member(
            family_id=self.family.pk,
            user=self.adult,
        )

        self.assertIsNone(family)


class ChildVisibilitySelectorTests(TestCase):
    PASSWORD = "StrongPass-8472!x"
    PIN = "482731"

    def setUp(self):
        self.primary = register_adult(
            email="selector.primary@example.com",
            alias="selector.primary",
            password=self.PASSWORD,
        )

        self.family = create_family(
            creator=self.primary,
            name="Familia Child Visibility",
        )

        self.primary_child = create_child_in_family(
            family=self.family,
            actor=self.primary,
            alias="selector.primary.child",
            birth_date=date(2015, 6, 15),
            pin=self.PIN,
        )

        self.secondary = register_adult(
            email="selector.secondary@example.com",
            alias="selector.secondary",
            password=self.PASSWORD,
        )

        FamilyMembership.objects.create(
            family=self.family,
            user=self.secondary,
            status=MembershipStatus.ACTIVE,
        )

    def test_primary_sees_child_with_active_relationship(self):
        children = list(
            list_children_for_guardian(
                family=self.family,
                guardian=self.primary,
            )
        )

        self.assertEqual(
            children,
            [self.primary_child],
        )

    def test_secondary_sees_child_with_active_relationship(self):
        GuardianRelationship.objects.create(
            family=self.family,
            guardian=self.secondary,
            child=self.primary_child,
            role=GuardianRole.SECONDARY,
            status=RelationshipStatus.ACTIVE,
            created_by=self.primary,
        )

        children = list(
            list_children_for_guardian(
                family=self.family,
                guardian=self.secondary,
            )
        )

        self.assertEqual(
            children,
            [self.primary_child],
        )

    def test_family_membership_alone_does_not_grant_child_visibility(self):
        children = list(
            list_children_for_guardian(
                family=self.family,
                guardian=self.secondary,
            )
        )

        self.assertEqual(
            children,
            [],
        )

    def test_revoked_relationship_does_not_grant_child_visibility(self):
        GuardianRelationship.objects.create(
            family=self.family,
            guardian=self.secondary,
            child=self.primary_child,
            role=GuardianRole.SECONDARY,
            status=RelationshipStatus.REVOKED,
            created_by=self.primary,
            revoked_by=self.primary,
            revoked_at=timezone.now(),
        )

        children = list(
            list_children_for_guardian(
                family=self.family,
                guardian=self.secondary,
            )
        )

        self.assertEqual(
            children,
            [],
        )

    def test_removed_child_membership_excludes_child(self):
        GuardianRelationship.objects.create(
            family=self.family,
            guardian=self.secondary,
            child=self.primary_child,
            role=GuardianRole.SECONDARY,
            status=RelationshipStatus.ACTIVE,
            created_by=self.primary,
        )

        membership = FamilyMembership.objects.get(
            family=self.family,
            user=self.primary_child,
        )

        membership.status = MembershipStatus.REMOVED
        membership.save(
            update_fields=[
                "status",
                "updated_at",
            ]
        )

        children = list(
            list_children_for_guardian(
                family=self.family,
                guardian=self.secondary,
            )
        )

        self.assertEqual(
            children,
            [],
        )

    def test_child_membership_without_guardian_relationship_is_not_visible(self):
        unrelated_child = register_child(
            alias="selector.unrelated.child",
            birth_date=date(2016, 8, 20),
            pin=self.PIN,
        )

        FamilyMembership.objects.create(
            family=self.family,
            user=unrelated_child,
            status=MembershipStatus.ACTIVE,
        )

        children = list(
            list_children_for_guardian(
                family=self.family,
                guardian=self.secondary,
            )
        )

        self.assertNotIn(
            unrelated_child,
            children,
        )

    def test_inactive_guardian_receives_no_children(self):
        GuardianRelationship.objects.create(
            family=self.family,
            guardian=self.secondary,
            child=self.primary_child,
            role=GuardianRole.SECONDARY,
            status=RelationshipStatus.ACTIVE,
            created_by=self.primary,
        )

        self.secondary.is_active = False
        self.secondary.save(
            update_fields=[
                "is_active",
                "updated_at",
            ]
        )

        children = list(
            list_children_for_guardian(
                family=self.family,
                guardian=self.secondary,
            )
        )

        self.assertEqual(
            children,
            [],
        )

class ChildAccessSelectorTests(TestCase):
    PASSWORD = "StrongPass-8472!x"
    PIN = "482731"

    def setUp(self):
        self.primary = register_adult(
            email="child.access.primary@example.com",
            alias="child.access.primary",
            password=self.PASSWORD,
        )

        self.family = create_family(
            creator=self.primary,
            name="Familia Child Access",
        )

        self.child = create_child_in_family(
            family=self.family,
            actor=self.primary,
            alias="child.access.child",
            birth_date=date(2015, 6, 15),
            pin=self.PIN,
        )

        self.secondary = register_adult(
            email="child.access.secondary@example.com",
            alias="child.access.secondary",
            password=self.PASSWORD,
        )

        self.secondary_membership = FamilyMembership.objects.create(
            family=self.family,
            user=self.secondary,
            status=MembershipStatus.ACTIVE,
        )

    def test_get_child_returns_child_for_active_guardian(self):
        child = get_child_for_guardian(
            family=self.family,
            child_id=self.child.pk,
            guardian=self.primary,
        )

        self.assertEqual(
            child,
            self.child,
        )

    def test_get_child_returns_none_when_membership_exists_without_guardianship(
        self,
    ):
        child = get_child_for_guardian(
            family=self.family,
            child_id=self.child.pk,
            guardian=self.secondary,
        )

        self.assertIsNone(child)

    def test_removed_guardian_membership_removes_child_visibility(self):
        GuardianRelationship.objects.create(
            family=self.family,
            guardian=self.secondary,
            child=self.child,
            role=GuardianRole.SECONDARY,
            status=RelationshipStatus.ACTIVE,
            created_by=self.primary,
        )

        self.secondary_membership.status = MembershipStatus.REMOVED
        self.secondary_membership.save(
            update_fields=[
                "status",
                "updated_at",
            ]
        )

        children = list(
            list_children_for_guardian(
                family=self.family,
                guardian=self.secondary,
            )
        )

        child = get_child_for_guardian(
            family=self.family,
            child_id=self.child.pk,
            guardian=self.secondary,
        )

        self.assertEqual(children, [])
        self.assertIsNone(child)

    def test_removed_child_membership_returns_none(self):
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

        child = get_child_for_guardian(
            family=self.family,
            child_id=self.child.pk,
            guardian=self.primary,
        )

        self.assertIsNone(child)


class GuardianVisibilitySelectorTests(TestCase):
    PASSWORD = "StrongPass-8472!x"
    PIN = "482731"

    def setUp(self):
        self.primary = register_adult(
            email="guardian.list.primary@example.com",
            alias="guardian.list.primary",
            password=self.PASSWORD,
        )

        self.family = create_family(
            creator=self.primary,
            name="Familia Guardian List",
        )

        self.child = create_child_in_family(
            family=self.family,
            actor=self.primary,
            alias="guardian.list.child",
            birth_date=date(2015, 6, 15),
            pin=self.PIN,
        )

        self.secondary = register_adult(
            email="guardian.list.secondary@example.com",
            alias="guardian.list.secondary",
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

    def test_primary_can_list_active_guardians(self):
        relationships = list(
            list_guardians_for_child(
                family=self.family,
                child=self.child,
                requester=self.primary,
            )
        )

        guardians = {
            relationship.guardian
            for relationship in relationships
        }

        self.assertEqual(
            guardians,
            {
                self.primary,
                self.secondary,
            },
        )

    def test_secondary_can_list_active_guardians(self):
        relationships = list(
            list_guardians_for_child(
                family=self.family,
                child=self.child,
                requester=self.secondary,
            )
        )

        guardians = {
            relationship.guardian
            for relationship in relationships
        }

        self.assertEqual(
            guardians,
            {
                self.primary,
                self.secondary,
            },
        )

    def test_family_member_without_guardianship_cannot_list_guardians(self):
        member = register_adult(
            email="guardian.list.member@example.com",
            alias="guardian.list.member",
            password=self.PASSWORD,
        )

        FamilyMembership.objects.create(
            family=self.family,
            user=member,
            status=MembershipStatus.ACTIVE,
        )

        relationships = list(
            list_guardians_for_child(
                family=self.family,
                child=self.child,
                requester=member,
            )
        )

        self.assertEqual(
            relationships,
            [],
        )

    def test_revoked_requester_relationship_removes_guardian_visibility(self):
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

        relationships = list(
            list_guardians_for_child(
                family=self.family,
                child=self.child,
                requester=self.secondary,
            )
        )

        self.assertEqual(
            relationships,
            [],
        )

    def test_revoked_guardian_is_excluded_from_list(self):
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

        relationships = list(
            list_guardians_for_child(
                family=self.family,
                child=self.child,
                requester=self.primary,
            )
        )

        guardians = {
            relationship.guardian
            for relationship in relationships
        }

        self.assertEqual(
            guardians,
            {self.primary},
        )

    def test_guardian_with_removed_membership_is_excluded(self):
        self.secondary_membership.status = MembershipStatus.REMOVED
        self.secondary_membership.save(
            update_fields=[
                "status",
                "updated_at",
            ]
        )

        relationships = list(
            list_guardians_for_child(
                family=self.family,
                child=self.child,
                requester=self.primary,
            )
        )

        guardians = {
            relationship.guardian
            for relationship in relationships
        }

        self.assertEqual(
            guardians,
            {self.primary},
        )

class GuardianInvitationSelectorTests(TestCase):
    PASSWORD = "StrongPass-8472!x"
    PIN = "482731"

    def setUp(self):
        self.primary = register_adult(
            email="selector.inv.primary@example.com",
            alias="selector.inv.primary",
            password=self.PASSWORD,
        )

        self.family = create_family(
            creator=self.primary,
            name="Familia Invitation Selectors",
        )

        self.child = create_child_in_family(
            family=self.family,
            actor=self.primary,
            alias="selector.inv.child",
            birth_date=date(2015, 6, 15),
            pin=self.PIN,
        )

        self.invitee = register_adult(
            email="selector.inv.invitee@example.com",
            alias="selector.inv.invitee",
            password=self.PASSWORD,
        )

    def _create_invitation(self):
        return create_guardian_invitation(
            family=self.family,
            child=self.child,
            actor=self.primary,
            invitee_email=self.invitee.email,
        )

    def test_primary_can_list_pending_invitations_for_child(self):
        invitation = self._create_invitation()

        invitations = list(
            list_pending_guardian_invitations_for_child(
                family=self.family,
                child=self.child,
                requester=self.primary,
            )
        )

        self.assertEqual(
            invitations,
            [invitation],
        )

    def test_non_primary_member_cannot_list_child_invitations(self):
        member = register_adult(
            email="selector.inv.member@example.com",
            alias="selector.inv.member",
            password=self.PASSWORD,
        )

        FamilyMembership.objects.create(
            family=self.family,
            user=member,
            status=MembershipStatus.ACTIVE,
        )

        invitations = list(
            list_pending_guardian_invitations_for_child(
                family=self.family,
                child=self.child,
                requester=member,
            )
        )

        self.assertEqual(
            invitations,
            [],
        )

    def test_secondary_cannot_list_pending_invitations_for_child(self):
        secondary = register_adult(
            email="selector.inv.secondary@example.com",
            alias="selector.inv.secondary",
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

        invitations = list(
            list_pending_guardian_invitations_for_child(
                family=self.family,
                child=self.child,
                requester=secondary,
            )
        )

        self.assertEqual(
            invitations,
            [],
        )

    def test_expired_pending_invitation_is_hidden_without_mutating_database(
        self,
    ):
        invitation = self._create_invitation()

        invitation.expires_at = timezone.now() - timedelta(seconds=1)
        invitation.save(
            update_fields=[
                "expires_at",
                "updated_at",
            ]
        )

        invitations = list(
            list_pending_guardian_invitations_for_child(
                family=self.family,
                child=self.child,
                requester=self.primary,
            )
        )

        invitation.refresh_from_db()

        self.assertEqual(
            invitations,
            [],
        )

        self.assertEqual(
            invitation.status,
            InvitationStatus.PENDING,
        )

        self.assertIsNone(
            invitation.resolved_at,
        )

    def test_invitee_can_list_received_pending_invitation(self):
        invitation = self._create_invitation()

        invitations = list(
            list_received_pending_guardian_invitations(
                invitee=self.invitee,
            )
        )

        self.assertEqual(
            invitations,
            [invitation],
        )

    def test_received_selector_excludes_expired_pending_invitation_without_writing(
        self,
    ):
        invitation = self._create_invitation()

        invitation.expires_at = timezone.now() - timedelta(seconds=1)
        invitation.save(
            update_fields=[
                "expires_at",
                "updated_at",
            ]
        )

        invitations = list(
            list_received_pending_guardian_invitations(
                invitee=self.invitee,
            )
        )

        invitation.refresh_from_db()

        self.assertEqual(
            invitations,
            [],
        )
        self.assertEqual(
            invitation.status,
            InvitationStatus.PENDING,
        )
        self.assertIsNone(
            invitation.resolved_at,
        )

    def test_received_selector_excludes_resolved_invitation(self):
        invitation = self._create_invitation()

        invitation.status = InvitationStatus.REJECTED
        invitation.resolved_at = timezone.now()
        invitation.save(
            update_fields=[
                "status",
                "resolved_at",
                "updated_at",
            ]
        )

        invitations = list(
            list_received_pending_guardian_invitations(
                invitee=self.invitee,
            )
        )

        self.assertEqual(
            invitations,
            [],
        )

    def test_received_selector_excludes_invitation_from_archived_family(self):
        self._create_invitation()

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

        invitations = list(
            list_received_pending_guardian_invitations(
                invitee=self.invitee,
            )
        )

        self.assertEqual(
            invitations,
            [],
        )

    def test_get_received_invitation_returns_owned_resolved_invitation(self):
        invitation = self._create_invitation()

        invitation.status = InvitationStatus.REJECTED
        invitation.resolved_at = timezone.now()
        invitation.save(
            update_fields=[
                "status",
                "resolved_at",
                "updated_at",
            ]
        )

        result = get_received_guardian_invitation(
            invitation_id=invitation.pk,
            invitee=self.invitee,
        )

        self.assertEqual(
            result,
            invitation,
        )

    def test_get_received_invitation_is_fail_closed_for_other_adult(self):
        invitation = self._create_invitation()

        other_adult = register_adult(
            email="selector.inv.other@example.com",
            alias="selector.inv.other",
            password=self.PASSWORD,
        )

        result = get_received_guardian_invitation(
            invitation_id=invitation.pk,
            invitee=other_adult,
        )

        self.assertIsNone(result)

class FinalGuardianInvitationSelectorTests(TestCase):
    PASSWORD = "StrongPass-8472!x"
    PIN = "482731"

    def setUp(self):
        self.primary = register_adult(
            email="selector.final.primary@example.com",
            alias="selector.final.primary",
            password=self.PASSWORD,
        )

        self.invitee = register_adult(
            email="selector.final.invitee@example.com",
            alias="selector.final.invitee",
            password=self.PASSWORD,
        )

        self.outsider = register_adult(
            email="selector.final.outsider@example.com",
            alias="selector.final.outsider",
            password=self.PASSWORD,
        )

        self.secondary = register_adult(
            email="selector.final.secondary@example.com",
            alias="selector.final.secondary",
            password=self.PASSWORD,
        )

        self.family = create_family(
            creator=self.primary,
            name="Family Final Selectors",
        )

        self.child = create_child_in_family(
            family=self.family,
            actor=self.primary,
            alias="selector.final.child",
            birth_date=date(2015, 6, 15),
            pin=self.PIN,
        )

        self.invitation = create_guardian_invitation(
            family=self.family,
            child=self.child,
            actor=self.primary,
            invitee_email=self.invitee.email,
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

    def test_active_family_member_can_resolve_invitation(self):
        invitation = get_guardian_invitation_for_active_member(
            invitation_id=self.invitation.id,
            user=self.primary,
        )

        self.assertIsNotNone(invitation)
        self.assertEqual(
            invitation.id,
            self.invitation.id,
        )

    def test_outsider_cannot_resolve_invitation(self):
        invitation = get_guardian_invitation_for_active_member(
            invitation_id=self.invitation.id,
            user=self.outsider,
        )

        self.assertIsNone(invitation)

    def test_primary_relationship_is_detected(self):
        result = is_current_primary_guardian(
            family=self.family,
            child=self.child,
            guardian=self.primary,
        )

        self.assertTrue(result)

    def test_secondary_relationship_is_not_primary(self):
        result = is_current_primary_guardian(
            family=self.family,
            child=self.child,
            guardian=self.secondary,
        )

        self.assertFalse(result)