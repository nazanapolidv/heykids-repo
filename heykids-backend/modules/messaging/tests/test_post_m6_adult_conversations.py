"""Post-M6: inbox adulto sin enumeración ni acceso histórico indebido."""

import uuid
from unittest.mock import patch

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import AccessToken

from modules.accounts.models import User
from modules.contacts.adult_models import AdultContactRelationship, AdultContactRequest
from modules.families.models import (
    Family, FamilyMembership, GuardianRelationship, GuardianRole,
    RelationshipStatus,
)
from modules.messaging.adult_conversation_services import resolve_child_adult_conversation
from modules.messaging.adult_message_services import send_child_adult_message
from modules.messaging.models import Conversation


class PostM6AdultConversationListTests(TestCase):
    def setUp(self):
        self.primary = User.objects.create_adult(
            email="p6l.primary@example.com", alias="p6l.primary",
            password="SecurePassword123!",
        )
        self.secondary = User.objects.create_adult(
            email="p6l.secondary@example.com", alias="p6l.secondary",
            password="SecurePassword123!",
        )
        self.outsider = User.objects.create_adult(
            email="p6l.outsider@example.com", alias="p6l.outsider",
            password="SecurePassword123!",
        )
        self.child = User.objects.create_child(alias="p6l.child")
        self.family = Family.objects.create(name="Post M6 list", created_by=self.primary)
        for actor in (self.primary, self.secondary, self.child):
            FamilyMembership.objects.create(family=self.family, user=actor)
        self.primary_relationship = GuardianRelationship.objects.create(
            family=self.family, guardian=self.primary, child=self.child,
            role=GuardianRole.PRIMARY, created_by=self.primary,
        )
        self.secondary_relationship = GuardianRelationship.objects.create(
            family=self.family, guardian=self.secondary, child=self.child,
            role=GuardianRole.SECONDARY, created_by=self.primary,
        )
        self.client = APIClient()
        throttle = patch("modules.messaging.api.throttling._consume")
        throttle.start()
        self.addCleanup(throttle.stop)
        self.url = reverse("messaging:adult-conversation-list")

    def _as(self, actor):
        self.client.credentials(
            HTTP_AUTHORIZATION=f"Bearer {AccessToken.for_user(actor)}",
        )

    def _conversation(self, *, child=None, adult=None):
        return resolve_child_adult_conversation(
            child=child or self.child, adult_id=(adult or self.primary).pk,
        ).conversation

    def test_primary_and_secondary_list_only_own_existing_chats(self):
        primary_chat = self._conversation()
        secondary_chat = self._conversation(adult=self.secondary)
        self._as(self.primary)
        before = Conversation.objects.count()
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(Conversation.objects.count(), before)
        self.assertEqual(len(response.data["results"]), 1)
        row = response.data["results"][0]
        self.assertEqual(row["conversation_id"], str(primary_chat.pk))
        self.assertEqual(row["child_id"], str(self.child.pk))
        self.assertEqual(row["child_alias"], self.child.alias)
        self.assertTrue(row["communication_enabled"])
        self.assertIsNone(row["last_message_at"])
        self.assertNotIn("email", row)
        self.assertEqual(response["Cache-Control"], "no-store, no-cache, max-age=0")
        self._as(self.secondary)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(
            [v["conversation_id"] for v in response.data["results"]],
            [str(secondary_chat.pk)],
        )
        self._as(self.outsider)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data["results"], [])

    def test_revoked_secondary_cannot_list_historical_chat(self):
        chat = self._conversation(adult=self.secondary)
        GuardianRelationship.objects.filter(pk=self.secondary_relationship.pk).update(
            status=RelationshipStatus.REVOKED,
            revoked_by=self.primary,
            revoked_at=timezone.now(),
        )
        self._as(self.secondary)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data["results"], [])
        self.assertTrue(Conversation.objects.filter(pk=chat.pk).exists())
        self._as(self.child)
        self.assertEqual(self.client.get(self.url).status_code, 403)

    def test_authorized_non_guardian_can_list_own_chat(self):
        now = timezone.now()
        request = AdultContactRequest.objects.create(
            family=self.family, child=self.child, adult=self.outsider,
            requested_by=self.primary, operation="ADD", status="APPROVED",
            adult_decision="ACCEPTED", adult_decided_at=now, resolved_at=now,
        )
        AdultContactRelationship.objects.create(
            child=self.child, adult=self.outsider, source_request=request,
        )
        chat = self._conversation(adult=self.outsider)
        self._as(self.outsider)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(
            [v["conversation_id"] for v in response.data["results"]],
            [str(chat.pk)],
        )

    def test_cursor_is_account_bound_tampered_rejected_and_unknown_query_rejected(self):
        for idx in range(3):
            child = User.objects.create_child(alias=f"p6l.extra{idx}")
            FamilyMembership.objects.create(family=self.family, user=child)
            GuardianRelationship.objects.create(
                family=self.family, guardian=self.primary, child=child,
                role=GuardianRole.PRIMARY, created_by=self.primary,
            )
            self._conversation(child=child)
        with patch(
            "modules.messaging.adult_conversation_list_services.ADULT_CONVERSATION_PAGE_SIZE", 2,
        ):
            self._as(self.primary)
            first = self.client.get(self.url)
            self.assertEqual(first.status_code, 200, first.data)
            self.assertTrue(first.data["has_more"])
            cursor = first.data["next_cursor"]
            second = self.client.get(self.url, {"cursor": cursor})
            self.assertEqual(second.status_code, 200, second.data)
            ids = [i["conversation_id"] for i in first.data["results"] + second.data["results"]]
            self.assertEqual(len(ids), len(set(ids)))
            self.assertEqual(len(ids), 3)
            self.assertEqual(self.client.get(self.url, {"cursor": cursor + "x"}).status_code, 400)
            self._as(self.secondary)
            self.assertEqual(self.client.get(self.url, {"cursor": cursor}).status_code, 400)
            self._as(self.primary)
            self.assertEqual(self.client.get(self.url, {"child_id": str(self.child.pk)}).status_code, 400)

    def test_last_message_metadata_without_plaintext(self):
        chat = self._conversation()
        sent = send_child_adult_message(
            conversation_id=chat.pk, sender=self.child,
            body="Hola tutor", client_message_id=uuid.uuid4(),
        ).message
        self._as(self.primary)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(len(response.data["results"]), 1)
        row = response.data["results"][0]
        self.assertIsNotNone(row["last_message_at"])
        self.assertNotIn("body", row)
        self.assertNotIn("ciphertext", row)
        self.assertNotIn("sender", row)
        self.assertEqual(Conversation.objects.get(pk=chat.pk).next_message_sequence, 2)
        self.assertEqual(sent.conversation_id, chat.pk)

    def test_suspended_adult_contact_loses_inbox_visibility(self):
        from modules.contacts.adult_models import AdultContactRelationshipStatus

        now = timezone.now()
        request = AdultContactRequest.objects.create(
            family=self.family, child=self.child, adult=self.outsider,
            requested_by=self.primary, operation="ADD", status="APPROVED",
            adult_decision="ACCEPTED", adult_decided_at=now, resolved_at=now,
        )
        relationship = AdultContactRelationship.objects.create(
            child=self.child, adult=self.outsider, source_request=request,
        )
        self._conversation(adult=self.outsider)
        AdultContactRelationship.objects.filter(pk=relationship.pk).update(
            status=AdultContactRelationshipStatus.SUSPENDED,
        )
        self._as(self.outsider)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data["results"], [])

    def test_adult_to_child_realtime_payload_for_both_participants(self):
        from modules.messaging.adult_realtime_services import (
            get_realtime_message_for_participant,
        )

        chat = self._conversation()
        message = send_child_adult_message(
            conversation_id=chat.pk,
            sender=self.primary,
            body="Hola de tu tutor",
            client_message_id=uuid.uuid4(),
        ).message
        child_view = get_realtime_message_for_participant(
            actor=self.child, conversation_id=chat.pk, message_id=message.pk,
        )
        adult_view = get_realtime_message_for_participant(
            actor=self.primary, conversation_id=chat.pk, message_id=message.pk,
        )
        self.assertIsNotNone(child_view)
        self.assertIsNotNone(adult_view)
        self.assertEqual(child_view.message.body, "Hola de tu tutor")
        self.assertFalse(child_view.message.sent_by_me)
        self.assertIsNone(child_view.message.client_message_id)
        self.assertTrue(adult_view.message.sent_by_me)
        self.assertEqual(adult_view.message.client_message_id, message.client_message_id)
