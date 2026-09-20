"""M4.5.17C5: paginación keyset CHILD_ADULT (servicio y contrato HTTP)."""
import uuid
from unittest.mock import patch

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import AccessToken

from modules.accounts.models import User
from modules.families.models import (
    Family, FamilyMembership, GuardianRelationship, GuardianRole,
    RelationshipStatus,
)
from modules.messaging.adult_conversation_services import resolve_child_adult_conversation
from modules.messaging.adult_message_services import (
    get_child_adult_message_page, send_child_adult_message,
)
from modules.messaging.exceptions import (
    CommunicationUnavailableError, InvalidCursorError,
)
from modules.messaging.pagination import encode_message_cursor


class M45AdultPaginationTests(TestCase):
    def setUp(self):
        self.primary = User.objects.create_adult(
            email="m45.c5.primary@example.com", alias="m45.c5.primary",
            password="SecurePassword123!",
        )
        self.child = User.objects.create_child(alias="m45.c5.child")
        self.outsider = User.objects.create_adult(
            email="m45.c5.outsider@example.com", alias="m45.c5.outsider",
            password="SecurePassword123!",
        )
        self.family = Family.objects.create(name="M45 C5", created_by=self.primary)
        for user in (self.primary, self.child):
            FamilyMembership.objects.create(family=self.family, user=user)
        self.guardian = GuardianRelationship.objects.create(
            family=self.family, guardian=self.primary, child=self.child,
            role=GuardianRole.PRIMARY, created_by=self.primary,
        )
        self.conversation = resolve_child_adult_conversation(
            child=self.child, adult_id=self.primary.pk,
        ).conversation
        self.messages = [
            send_child_adult_message(
                conversation_id=self.conversation.pk, sender=self.child,
                body=f"mensaje {i}", client_message_id=uuid.uuid4(),
            ).message
            for i in range(1, 6)
        ]
        self.client = APIClient()
        throttle = patch("modules.messaging.api.throttling._consume")
        throttle.start()
        self.addCleanup(throttle.stop)
        self.url = reverse(
            "messaging:adult-conversation-messages",
            kwargs={"conversation_id": self.conversation.pk},
        )

    def auth(self, user):
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {AccessToken.for_user(user)}")

    def page(self, **kwargs):
        return get_child_adult_message_page(
            conversation_id=self.conversation.pk, actor=self.child, **kwargs,
        )

    def test_page_001_initial_before_walks_history_without_duplicates(self):
        latest = self.page(limit=2)
        self.assertEqual([v.message.sequence for v in latest.results], [4, 5])
        self.assertTrue(latest.has_more)
        self.assertIsNotNone(latest.next_cursor)
        middle = self.page(before=latest.next_cursor, limit=2)
        self.assertEqual([v.message.sequence for v in middle.results], [2, 3])
        self.assertTrue(middle.has_more)
        oldest = self.page(before=middle.next_cursor, limit=2)
        self.assertEqual([v.message.sequence for v in oldest.results], [1])
        self.assertFalse(oldest.has_more)
        self.assertIsNone(oldest.next_cursor)

    def test_page_002_after_walks_forward_without_duplicates(self):
        anchor = self.messages[1]
        cursor = encode_message_cursor(
            conversation_id=self.conversation.pk,
            sequence=anchor.sequence, message_id=anchor.pk,
        )
        middle = self.page(after=cursor, limit=2)
        self.assertEqual([v.message.sequence for v in middle.results], [3, 4])
        self.assertTrue(middle.has_more)
        latest = self.page(after=middle.next_cursor, limit=2)
        self.assertEqual([v.message.sequence for v in latest.results], [5])
        self.assertFalse(latest.has_more)

    def test_page_003_forged_cross_conversation_and_fake_anchor_rejected(self):
        with self.assertRaises(InvalidCursorError):
            self.page(before="invalid", limit=2)
        wrong_conversation = encode_message_cursor(
            conversation_id=uuid.uuid4(), sequence=2,
            message_id=self.messages[1].pk,
        )
        with self.assertRaises(InvalidCursorError):
            self.page(before=wrong_conversation, limit=2)
        fake_anchor = encode_message_cursor(
            conversation_id=self.conversation.pk, sequence=2,
            message_id=uuid.uuid4(),
        )
        with self.assertRaises(InvalidCursorError):
            self.page(before=fake_anchor, limit=2)

    def test_page_004_revoked_adult_denied_before_cursor_parse_child_retains_history(self):
        GuardianRelationship.objects.filter(pk=self.guardian.pk).update(
            status=RelationshipStatus.REVOKED,
            revoked_by=self.primary, revoked_at=timezone.now(),
        )
        with self.assertRaises(CommunicationUnavailableError):
            get_child_adult_message_page(
                conversation_id=self.conversation.pk, actor=self.primary,
                before="invalid", limit=2,
            )
        self.assertEqual(
            [i.message.sequence for i in self.page(limit=2).results], [4, 5],
        )

    def test_page_005_http_paginates_and_preserves_response_contract(self):
        self.auth(self.child)
        first = self.client.get(self.url, {"limit": 2})
        self.assertEqual(first.status_code, 200, first.data)
        self.assertEqual([item["sequence"] for item in first.data["results"]], [4, 5])
        self.assertTrue(first.data["has_more"])
        self.assertTrue(first.data["next_cursor"])
        next_page = self.client.get(self.url, {
            "limit": 2, "before": first.data["next_cursor"],
        })
        self.assertEqual(next_page.status_code, 200, next_page.data)
        self.assertEqual([item["sequence"] for item in next_page.data["results"]], [2, 3])

    def test_page_006_http_strict_query_validation_and_cursor(self):
        self.auth(self.child)
        for params in (
            {"limit": 0}, {"limit": 101}, {"limit": "invalid"},
            {"before": "x", "after": "y"}, {"before": "invalid"},
            {"unknown": "value"},
        ):
            response = self.client.get(self.url, params)
            self.assertEqual(response.status_code, 400, (params, response.data))

    def test_page_007_http_revoked_adult_denied_child_history_kept(self):
        GuardianRelationship.objects.filter(pk=self.guardian.pk).update(
            status=RelationshipStatus.REVOKED,
            revoked_by=self.primary, revoked_at=timezone.now(),
        )
        self.auth(self.primary)
        denied = self.client.get(self.url, {"before": "invalid"})
        self.assertEqual(denied.status_code, 409, denied.data)
        self.auth(self.child)
        allowed = self.client.get(self.url, {"limit": 2})
        self.assertEqual(allowed.status_code, 200, allowed.data)
        self.assertEqual(len(allowed.data["results"]), 2)

    def test_page_008_http_outsider_cannot_probe_cursor_or_history(self):
        self.auth(self.outsider)
        response = self.client.get(self.url, {"before": "invalid"})
        self.assertEqual(response.status_code, 404, response.data)
