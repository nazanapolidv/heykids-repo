"""Post-M6: discovery seguro de adultos para cuentas infantiles."""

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
from modules.messaging.models import Conversation


class PostM6AdultCounterpartTests(TestCase):
    def setUp(self):
        self.primary = User.objects.create_adult(
            email="p6.primary@example.com", alias="p6.primary",
            password="SecurePassword123!",
        )
        self.secondary = User.objects.create_adult(
            email="p6.secondary@example.com", alias="p6.secondary",
            password="SecurePassword123!",
        )
        self.outsider = User.objects.create_adult(
            email="p6.outsider@example.com", alias="p6.outsider",
            password="SecurePassword123!",
        )
        self.child = User.objects.create_child(alias="p6.child")
        self.other_child = User.objects.create_child(alias="p6.otherchild")
        self.family = Family.objects.create(name="P6 family", created_by=self.primary)
        for user in (self.primary, self.secondary, self.child):
            FamilyMembership.objects.create(family=self.family, user=user)
        GuardianRelationship.objects.create(
            family=self.family, guardian=self.primary, child=self.child,
            role=GuardianRole.PRIMARY, created_by=self.primary,
        )
        self.secondary_relationship = GuardianRelationship.objects.create(
            family=self.family, guardian=self.secondary, child=self.child,
            role=GuardianRole.SECONDARY, created_by=self.primary,
        )
        self.client = APIClient()
        throttler = patch("modules.messaging.api.throttling._consume")
        throttler.start()
        self.addCleanup(throttler.stop)
        self.url = reverse("messaging:adult-counterpart-list")

    def _as(self, actor):
        self.client.credentials(
            HTTP_AUTHORIZATION=f"Bearer {AccessToken.for_user(actor)}",
        )

    def test_only_linked_adults_are_visible_without_materializing_conversations(self):
        self._as(self.child)
        before = Conversation.objects.count()
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(Conversation.objects.count(), before)
        self.assertEqual(response.data["has_more"], False)
        self.assertIsNone(response.data["next_cursor"])
        rows = {item["adult_id"]: item for item in response.data["results"]}
        self.assertEqual(set(rows), {str(self.primary.pk), str(self.secondary.pk)})
        for row in rows.values():
            self.assertTrue(row["communication_enabled"])
            self.assertIsNone(row["conversation_id"])
            self.assertIsNone(row["last_message_at"])
        self.assertEqual(response["Cache-Control"], "no-store, no-cache, max-age=0")

    def test_historical_conversation_remains_visible_but_disabled_on_revoke(self):
        conversation = resolve_child_adult_conversation(
            child=self.child, adult_id=self.secondary.pk,
        ).conversation
        GuardianRelationship.objects.filter(pk=self.secondary_relationship.pk).update(
            status=RelationshipStatus.REVOKED,
            revoked_by=self.primary,
            revoked_at=timezone.now(),
        )
        self._as(self.child)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200, response.data)
        rows = {item["adult_id"]: item for item in response.data["results"]}
        self.assertEqual(rows[str(self.secondary.pk)]["conversation_id"], str(conversation.pk))
        self.assertFalse(rows[str(self.secondary.pk)]["communication_enabled"])

    def test_active_adult_contact_is_listed_and_cannot_discover_strangers(self):
        now = timezone.now()
        request = AdultContactRequest.objects.create(
            family=self.family, child=self.child, adult=self.outsider,
            requested_by=self.primary, operation="ADD", status="APPROVED",
            adult_decision="ACCEPTED", adult_decided_at=now, resolved_at=now,
        )
        AdultContactRelationship.objects.create(
            child=self.child, adult=self.outsider, source_request=request,
        )
        self._as(self.child)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200, response.data)
        found = [i for i in response.data["results"]
                 if i["adult_id"] == str(self.outsider.pk)]
        self.assertEqual(len(found), 1)
        self.assertTrue(found[0]["communication_enabled"])

    def test_child_scope_adult_forbidden_and_unknown_query_rejected(self):
        self._as(self.other_child)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data["results"], [])
        self._as(self.primary)
        self.assertEqual(self.client.get(self.url).status_code, 403)
        self._as(self.child)
        self.assertEqual(self.client.get(self.url, {"child_id": str(self.other_child.pk)}).status_code, 400)

    def test_cursor_is_scoped_to_the_child_and_tampering_is_rejected(self):
        third = User.objects.create_adult(
            email="p6.third@example.com", alias="p6.third",
            password="SecurePassword123!",
        )
        FamilyMembership.objects.create(family=self.family, user=third)
        GuardianRelationship.objects.create(
            family=self.family, guardian=third, child=self.child,
            role=GuardianRole.SECONDARY, created_by=self.primary,
        )
        with patch(
            "modules.messaging.adult_counterpart_services.ADULT_COUNTERPART_PAGE_SIZE", 2,
        ):
            self._as(self.child)
            page1 = self.client.get(self.url)
            self.assertEqual(page1.status_code, 200, page1.data)
            self.assertTrue(page1.data["has_more"])
            cursor = page1.data["next_cursor"]
            page2 = self.client.get(self.url, {"cursor": cursor})
            self.assertEqual(page2.status_code, 200, page2.data)
            self.assertFalse(page2.data["has_more"])
            ids = [v["adult_id"] for v in page1.data["results"] + page2.data["results"]]
            self.assertEqual(len(ids), len(set(ids)))
            self.assertEqual(len(ids), 3)
            self.assertEqual(self.client.get(self.url, {"cursor": cursor + "x"}).status_code, 400)
            self._as(self.other_child)
            self.assertEqual(self.client.get(self.url, {"cursor": cursor}).status_code, 400)

    def test_inactive_guardian_without_conversation_is_not_discoverable(self):
        User.objects.filter(pk=self.secondary.pk).update(is_active=False)
        self._as(self.child)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200, response.data)
        ids = {row["adult_id"] for row in response.data["results"]}
        self.assertEqual(ids, {str(self.primary.pk)})

    def test_historical_inactive_guardian_stays_visible_but_disabled(self):
        conversation = resolve_child_adult_conversation(
            child=self.child, adult_id=self.secondary.pk,
        ).conversation
        User.objects.filter(pk=self.secondary.pk).update(is_active=False)
        self._as(self.child)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200, response.data)
        rows = {row["adult_id"]: row for row in response.data["results"]}
        history = rows[str(self.secondary.pk)]
        self.assertEqual(history["conversation_id"], str(conversation.pk))
        self.assertFalse(history["communication_enabled"])

    def test_cursor_skips_stale_candidates_without_creating_empty_pages(self):
        third = User.objects.create_adult(
            email="p6.fourth@example.com", alias="p6.fourth",
            password="SecurePassword123!",
        )
        FamilyMembership.objects.create(family=self.family, user=third)
        GuardianRelationship.objects.create(
            family=self.family, guardian=third, child=self.child,
            role=GuardianRole.SECONDARY, created_by=self.primary,
        )
        User.objects.filter(pk=self.secondary.pk).update(is_active=False)
        self._as(self.child)
        with patch(
            "modules.messaging.adult_counterpart_services.ADULT_COUNTERPART_PAGE_SIZE", 1,
        ):
            found = []
            cursor = None
            for _ in range(3):
                response = self.client.get(
                    self.url, {"cursor": cursor} if cursor else {},
                )
                self.assertEqual(response.status_code, 200, response.data)
                self.assertEqual(len(response.data["results"]), 1)
                found.extend(row["adult_id"] for row in response.data["results"])
                if not response.data["has_more"]:
                    self.assertIsNone(response.data["next_cursor"])
                    break
                cursor = response.data["next_cursor"]
            self.assertEqual(set(found), {str(self.primary.pk), str(third.pk)})
            self.assertEqual(len(found), 2)
