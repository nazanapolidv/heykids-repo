"""M4.5.17C3: contratos HTTP CHILD_ADULT con DB de prueba.

No habilitar WS adulto durante este bloque.
"""
import uuid
from unittest.mock import patch

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import AccessToken

from modules.accounts.models import User
from modules.families.models import Family, FamilyMembership, GuardianRelationship, GuardianRole, RelationshipStatus
from modules.messaging.models import Conversation, Message


class M45AdultHTTPTests(TestCase):
    def setUp(self):
        self.primary = User.objects.create_adult(
            email="m45.http.primary@example.com", alias="m45.http.primary",
            password="SecurePassword123!",
        )
        self.child = User.objects.create_child(alias="m45.http.child")
        self.outsider = User.objects.create_adult(
            email="m45.http.outsider@example.com", alias="m45.http.outsider",
            password="SecurePassword123!",
        )
        self.family = Family.objects.create(name="M45 HTTP", created_by=self.primary)
        for member in (self.primary, self.child):
            FamilyMembership.objects.create(family=self.family, user=member)
        self.guardian = GuardianRelationship.objects.create(
            family=self.family, guardian=self.primary, child=self.child,
            role=GuardianRole.PRIMARY, created_by=self.primary,
        )
        self.client = APIClient()
        throttle = patch("modules.messaging.api.throttling._consume")
        throttle.start()
        self.addCleanup(throttle.stop)
        self.resolve_url = reverse("messaging:adult-conversation-resolve")

    def auth(self, user):
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {AccessToken.for_user(user)}")

    def resolve(self):
        self.auth(self.child)
        return self.client.post(
            self.resolve_url, {"adult_id": str(self.primary.pk)}, format="json",
        )

    def messages_url(self, conversation_id):
        return reverse(
            "messaging:adult-conversation-messages",
            kwargs={"conversation_id": conversation_id},
        )

    def send(self, conversation_id, *, body="Hola", identifier=None):
        return self.client.post(
            self.messages_url(conversation_id),
            {"body": body, "client_message_id": str(identifier or uuid.uuid4())},
            format="json",
        )

    def test_http_001_child_resolves_once_without_duplicate(self):
        first = self.resolve()
        self.assertEqual(first.status_code, 201, first.data)
        second = self.resolve()
        self.assertEqual(second.status_code, 200, second.data)
        self.assertEqual(first.data["id"], second.data["id"])
        self.assertEqual(Conversation.objects.count(), 1)

    def test_http_002_adult_cannot_resolve_child_history(self):
        self.auth(self.primary)
        response = self.client.post(
            self.resolve_url, {"adult_id": str(self.primary.pk)}, format="json",
        )
        self.assertEqual(response.status_code, 403)
        self.assertEqual(Conversation.objects.count(), 0)

    def test_http_003_child_and_guardian_send_and_read(self):
        conversation_id = self.resolve().data["id"]
        first = self.send(conversation_id, body="Hola")
        self.assertEqual(first.status_code, 201, first.data)
        self.assertEqual(first.data["body"], "Hola")
        self.auth(self.primary)
        page = self.client.get(self.messages_url(conversation_id))
        self.assertEqual(page.status_code, 200, page.data)
        self.assertEqual([m["body"] for m in page.data["results"]], ["Hola"])
        response = self.send(conversation_id, body="Hola hijo")
        self.assertEqual(response.status_code, 201, response.data)
        self.auth(self.child)
        page = self.client.get(self.messages_url(conversation_id))
        self.assertEqual([m["body"] for m in page.data["results"]], ["Hola", "Hola hijo"])

    def test_http_004_outsider_cannot_read_or_send(self):
        conversation_id = self.resolve().data["id"]
        self.auth(self.outsider)
        read = self.client.get(self.messages_url(conversation_id))
        self.assertEqual(read.status_code, 404, read.data)
        sent = self.send(conversation_id)
        self.assertEqual(sent.status_code, 404, sent.data)
        self.assertEqual(Message.objects.count(), 0)

    def test_http_005_revoked_guardian_cannot_read_or_send_child_keeps_history(self):
        conversation_id = self.resolve().data["id"]
        self.assertEqual(self.send(conversation_id).status_code, 201)
        GuardianRelationship.objects.filter(pk=self.guardian.pk).update(
            status=RelationshipStatus.REVOKED, revoked_by=self.primary,
            revoked_at=timezone.now(),
        )
        self.auth(self.primary)
        read = self.client.get(self.messages_url(conversation_id))
        self.assertEqual(read.status_code, 409, read.data)
        self.assertEqual(self.send(conversation_id).status_code, 409)
        self.auth(self.child)
        history = self.client.get(self.messages_url(conversation_id))
        self.assertEqual(history.status_code, 200, history.data)
        self.assertEqual(len(history.data["results"]), 1)
        self.assertEqual(self.send(conversation_id).status_code, 409)

    def test_http_006_idempotency_and_strict_input(self):
        conversation_id = self.resolve().data["id"]
        identifier = uuid.uuid4()
        first = self.send(conversation_id, identifier=identifier)
        self.assertEqual(first.status_code, 201, first.data)
        second = self.send(conversation_id, identifier=identifier)
        self.assertEqual(second.status_code, 200, second.data)
        self.assertEqual(first.data["id"], second.data["id"])
        self.assertEqual(self.send(conversation_id, body="Distinto", identifier=identifier).status_code, 409)
        self.assertEqual(Message.objects.count(), 1)
        malformed = self.client.post(
            self.messages_url(conversation_id),
            {"client_message_id": str(uuid.uuid4()), "body": "A", "unexpected": 1},
            format="json",
        )
        self.assertEqual(malformed.status_code, 400)
