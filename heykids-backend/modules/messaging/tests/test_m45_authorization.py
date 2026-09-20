"""M4.5.17A: política de autorización actual. No prueba aún send/HTTP/WS."""
from datetime import timedelta

from django.test import TestCase
from django.utils import timezone

from modules.accounts.models import User
from modules.contacts.adult_models import (
    AdultCommunicationRestriction, AdultContactRelationship,
    AdultContactRelationshipStatus, AdultContactRequest,
)
from modules.families.models import (
    Family, FamilyMembership, GuardianRelationship,
    GuardianRole, GuardianReplacementGrace, GuardianGraceStatus,
    MembershipStatus, RelationshipStatus,
)
from modules.messaging.authorization import (
    current_child_eligibility, current_communication_authorization,
)


class M45AuthorizationTests(TestCase):
    def setUp(self):
        self.primary = User.objects.create_adult(
            email='m45.auth.primary@example.com', alias='m45.auth.primary',
            password='TestPassword123!',
        )
        self.secondary = User.objects.create_adult(
            email='m45.auth.secondary@example.com', alias='m45.auth.secondary',
            password='TestPassword123!',
        )
        self.adult = User.objects.create_adult(
            email='m45.auth.contact@example.com', alias='m45.auth.contact',
            password='TestPassword123!',
        )
        self.child = User.objects.create_child(alias='m45.auth.child')
        self.family = Family.objects.create(name='M4.5 authorization', created_by=self.primary)
        for member in (self.primary, self.secondary, self.child):
            FamilyMembership.objects.create(family=self.family, user=member)
        self.primary_rel = GuardianRelationship.objects.create(
            family=self.family, child=self.child, guardian=self.primary,
            role=GuardianRole.PRIMARY, created_by=self.primary,
        )
        self.secondary_rel = None
        self.adult_rel = None

    def add_secondary(self):
        self.secondary_rel = GuardianRelationship.objects.create(
            family=self.family, child=self.child, guardian=self.secondary,
            role=GuardianRole.SECONDARY, created_by=self.primary,
        )

    def add_adult_contact(self):
        now = timezone.now()
        request = AdultContactRequest.objects.create(
            family=self.family, child=self.child, adult=self.adult,
            requested_by=self.primary, operation='ADD', status='APPROVED',
            adult_decision='ACCEPTED', adult_decided_at=now, resolved_at=now,
        )
        self.adult_rel = AdultContactRelationship.objects.create(
            child=self.child, adult=self.adult, source_request=request,
        )

    def test_m45_auth_001_initial_single_primary_ineligible(self):
        self.assertEqual(current_child_eligibility(child_id=self.child.pk),
                         (self.family.pk, False))

    def test_m45_auth_002_double_guardianship_eligible(self):
        self.add_secondary()
        self.assertEqual(current_child_eligibility(child_id=self.child.pk),
                         (self.family.pk, True))

    def test_m45_auth_003_guardian_chat_does_not_need_secondary(self):
        auth = current_communication_authorization(
            child_id=self.child.pk, counterpart_id=self.primary.pk)
        self.assertEqual(auth.authorization_type, 'GUARDIAN_RELATIONSHIP')
        self.assertEqual(auth.relationship_id, self.primary_rel.pk)

    def test_m45_auth_004_non_guardian_denied_without_double_guardianship(self):
        self.add_adult_contact()
        self.assertIsNone(current_communication_authorization(
            child_id=self.child.pk, counterpart_id=self.adult.pk))

    def test_m45_auth_005_active_adult_contact_with_two_guardians(self):
        self.add_secondary()
        self.add_adult_contact()
        auth = current_communication_authorization(
            child_id=self.child.pk, counterpart_id=self.adult.pk)
        self.assertEqual(auth.authorization_type, 'ADULT_CONTACT_RELATIONSHIP')
        self.assertEqual(auth.relationship_id, self.adult_rel.pk)

    def test_m45_auth_006_grace_before_expiry(self):
        now = timezone.now()
        formerly_secondary = GuardianRelationship.objects.create(
            family=self.family, child=self.child, guardian=self.secondary,
            role=GuardianRole.SECONDARY, created_by=self.primary,
        )
        GuardianRelationship.objects.filter(pk=formerly_secondary.pk).update(
            status=RelationshipStatus.REVOKED, revoked_by=self.primary,
            revoked_at=now,
        )
        GuardianReplacementGrace.objects.create(
            family=self.family, child=self.child,
            revoked_relationship=formerly_secondary,
            started_at=now, expires_at=now + timedelta(days=7),
            status=GuardianGraceStatus.ACTIVE,
        )
        self.assertEqual(current_child_eligibility(
            child_id=self.child.pk, now=now + timedelta(days=6)),
            (self.family.pk, True))
        self.assertEqual(current_child_eligibility(
            child_id=self.child.pk, now=now + timedelta(days=7)),
            (self.family.pk, False))

    def test_m45_auth_007_inactive_secondary_cannot_count(self):
        self.add_secondary()
        self.secondary.is_active = False
        self.secondary.save(update_fields=['is_active'])
        self.assertEqual(current_child_eligibility(child_id=self.child.pk),
                         (self.family.pk, False))

    def test_m45_auth_008_removed_membership_cannot_count(self):
        self.add_secondary()
        FamilyMembership.objects.filter(family=self.family, user=self.secondary).update(
            status=MembershipStatus.REMOVED)
        self.assertEqual(current_child_eligibility(child_id=self.child.pk),
                         (self.family.pk, False))

    def test_m45_auth_009_persistent_restriction_overrides_guardianship(self):
        self.add_secondary()
        self.add_adult_contact()
        guardian_rel = GuardianRelationship.objects.create(
            family=self.family, child=self.child, guardian=self.adult,
            role=GuardianRole.SECONDARY, created_by=self.primary,
        )
        FamilyMembership.objects.create(family=self.family, user=self.adult)
        self.assertIsNotNone(current_communication_authorization(
            child_id=self.child.pk, counterpart_id=self.adult.pk))
        AdultCommunicationRestriction.objects.create(
            child=self.child, adult=self.adult, source_relationship=self.adult_rel,
        )
        self.assertIsNone(current_communication_authorization(
            child_id=self.child.pk, counterpart_id=self.adult.pk))

    def test_m45_auth_010_suspended_contact_cannot_fallback_to_guardian(self):
        self.add_secondary()
        self.add_adult_contact()
        FamilyMembership.objects.create(family=self.family, user=self.adult)
        GuardianRelationship.objects.create(
            family=self.family, child=self.child, guardian=self.adult,
            role=GuardianRole.SECONDARY, created_by=self.primary,
        )
        AdultContactRelationship.objects.filter(pk=self.adult_rel.pk).update(
            status=AdultContactRelationshipStatus.SUSPENDED,
        )
        self.assertIsNone(current_communication_authorization(
            child_id=self.child.pk, counterpart_id=self.adult.pk))

    def test_m45_auth_011_revoked_guardian_cannot_chat(self):
        GuardianRelationship.objects.filter(pk=self.primary_rel.pk).update(
            status=RelationshipStatus.REVOKED,
            revoked_by=self.secondary, revoked_at=timezone.now(),
        )
        self.assertIsNone(current_communication_authorization(
            child_id=self.child.pk, counterpart_id=self.primary.pk))
