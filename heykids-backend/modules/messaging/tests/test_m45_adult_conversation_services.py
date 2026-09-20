"""M4.5.17C1: pruebas de la resolución interna de conversaciones adulto-menor."""
from django.test import TestCase
from django.utils import timezone

from modules.accounts.models import User
from modules.contacts.adult_models import (
    AdultContactRelationship, AdultContactRelationshipStatus, AdultContactRequest,
)
from modules.families.models import (
    Family, FamilyMembership, GuardianRelationship, GuardianRole,
)
from modules.messaging.adult_conversation_services import resolve_child_adult_conversation
from modules.messaging.exceptions import (
    CommunicationUnavailableError, ConversationNotFoundError,
)
from modules.messaging.models import Conversation, ConversationKey, Message, ConversationType


class M45AdultConversationServiceTests(TestCase):
    def setUp(self):
        self.primary = User.objects.create_adult(
            email="m45.c1.primary@example.com", alias="m45.c1.primary",
            password="SecurePassword123!",
        )
        self.secondary = User.objects.create_adult(
            email="m45.c1.secondary@example.com", alias="m45.c1.secondary",
            password="SecurePassword123!",
        )
        self.adult = User.objects.create_adult(
            email="m45.c1.adult@example.com", alias="m45.c1.adult",
            password="SecurePassword123!",
        )
        self.child = User.objects.create_child(alias="m45.c1.child")
        self.outsider = User.objects.create_child(alias="m45.c1.outsider")
        self.family = Family.objects.create(name="M45 C1", created_by=self.primary)
        for member in (self.primary, self.secondary, self.child):
            FamilyMembership.objects.create(family=self.family, user=member)
        GuardianRelationship.objects.create(
            family=self.family, child=self.child, guardian=self.primary,
            role=GuardianRole.PRIMARY, created_by=self.primary,
        )

    def add_second_guardian(self):
        GuardianRelationship.objects.create(
            family=self.family, child=self.child, guardian=self.secondary,
            role=GuardianRole.SECONDARY, created_by=self.primary,
        )

    def add_adult_contact(self):
        now = timezone.now()
        request = AdultContactRequest.objects.create(
            family=self.family, child=self.child, adult=self.adult,
            requested_by=self.primary, operation="ADD", status="APPROVED",
            adult_decision="ACCEPTED", adult_decided_at=now, resolved_at=now,
        )
        return AdultContactRelationship.objects.create(
            child=self.child, adult=self.adult, source_request=request,
        )

    def test_c1_001_guardian_resolves_without_second_guardian(self):
        result = resolve_child_adult_conversation(
            child=self.child, adult_id=self.primary.pk,
        )
        self.assertTrue(result.created)
        self.assertEqual(result.conversation.conversation_type, ConversationType.CHILD_ADULT)
        self.assertEqual(result.conversation.child_id, self.child.pk)
        self.assertEqual(result.conversation.adult_id, self.primary.pk)
        self.assertEqual(ConversationKey.objects.count(), 0)
        self.assertEqual(Message.objects.count(), 0)

    def test_c1_002_non_guardian_cannot_create_without_double_guardianship(self):
        self.add_adult_contact()
        with self.assertRaises(CommunicationUnavailableError):
            resolve_child_adult_conversation(child=self.child, adult_id=self.adult.pk)
        self.assertEqual(Conversation.objects.count(), 0)

    def test_c1_003_authorized_adult_reuses_same_conversation_with_guardianship(self):
        self.add_second_guardian()
        self.add_adult_contact()
        first = resolve_child_adult_conversation(child=self.child, adult_id=self.adult.pk)
        self.assertTrue(first.created)
        FamilyMembership.objects.create(family=self.family, user=self.adult)
        GuardianRelationship.objects.create(
            family=self.family, child=self.child, guardian=self.adult,
            role=GuardianRole.SECONDARY, created_by=self.primary,
        )
        second = resolve_child_adult_conversation(child=self.child, adult_id=self.adult.pk)
        self.assertFalse(second.created)
        self.assertEqual(first.conversation.pk, second.conversation.pk)
        self.assertEqual(Conversation.objects.count(), 1)

    def test_c1_004_child_can_resolve_own_history_after_suspension(self):
        self.add_second_guardian()
        relation = self.add_adult_contact()
        first = resolve_child_adult_conversation(child=self.child, adult_id=self.adult.pk)
        AdultContactRelationship.objects.filter(pk=relation.pk).update(
            status=AdultContactRelationshipStatus.SUSPENDED,
        )
        second = resolve_child_adult_conversation(child=self.child, adult_id=self.adult.pk)
        self.assertFalse(second.created)
        self.assertEqual(first.conversation.pk, second.conversation.pk)
        # Un usuario ajeno no obtiene la conversación de este menor.
        with self.assertRaises(CommunicationUnavailableError):
            resolve_child_adult_conversation(child=self.outsider, adult_id=self.adult.pk)

    def test_c1_005_rejects_non_adult_target(self):
        with self.assertRaises(ConversationNotFoundError):
            resolve_child_adult_conversation(child=self.child, adult_id=self.outsider.pk)
        self.assertEqual(Conversation.objects.count(), 0)
