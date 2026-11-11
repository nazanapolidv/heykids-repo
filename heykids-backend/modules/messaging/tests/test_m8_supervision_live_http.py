"""M8 — Integración HTTP real de supervisión con base de test."""

import json
import uuid
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import ProxyHandler, Request, build_opener

from django.test import LiveServerTestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import AccessToken

from modules.accounts.models import User
from modules.audit.models import AuditEvent
from modules.families.models import (
    Family,
    FamilyMembership,
    GuardianRelationship,
    GuardianRole,
    RelationshipStatus,
)


@override_settings(
    M45_SUPERVISION_API_ENABLED=True,
    M45_ADULT_ADMIN_API_ENABLED=False,
)
class M8SupervisionLiveHTTPTests(LiveServerTestCase):
    def setUp(self):
        self.primary = User.objects.create_adult(
            email="m8.primary@example.com",
            alias="m8.primary",
            password="SecurePassword123!",
        )
        self.secondary = User.objects.create_adult(
            email="m8.secondary@example.com",
            alias="m8.secondary",
            password="SecurePassword123!",
        )
        self.outsider = User.objects.create_adult(
            email="m8.outsider@example.com",
            alias="m8.outsider",
            password="SecurePassword123!",
        )
        self.child = User.objects.create_child(alias="m8.child")

        family = Family.objects.create(
            name="M8 HTTP Test Family",
            created_by=self.primary,
        )

        for user in (self.primary, self.secondary, self.child):
            FamilyMembership.objects.create(
                family=family,
                user=user,
            )

        GuardianRelationship.objects.create(
            family=family,
            guardian=self.primary,
            child=self.child,
            role=GuardianRole.PRIMARY,
            created_by=self.primary,
        )

        self.secondary_relationship = GuardianRelationship.objects.create(
            family=family,
            guardian=self.secondary,
            child=self.child,
            role=GuardianRole.SECONDARY,
            created_by=self.primary,
        )

        throttle = patch("modules.messaging.api.throttling._consume")
        throttle.start()
        self.addCleanup(throttle.stop)

    def list_url(self):
        return reverse(
            "messaging:supervision-conversation-list",
            kwargs={"child_id": self.child.pk},
        )

    def detail_url(self, conversation_id):
        return reverse(
            "messaging:supervision-conversation-detail",
            kwargs={
                "child_id": self.child.pk,
                "conversation_id": conversation_id,
            },
        )

    def messages_url(self, conversation_id):
        return reverse(
            "messaging:supervision-conversation-messages",
            kwargs={
                "child_id": self.child.pk,
                "conversation_id": conversation_id,
            },
        )

    def http_get(self, user, path):
        token = str(AccessToken.for_user(user))

        request = Request(
            f"{self.live_server_url}{path}",
            headers={
                "Authorization": f"Bearer {token}",
                "Accept": "application/json",
            },
        )

        opener = build_opener(ProxyHandler({}))

        try:
            with opener.open(request, timeout=10) as response:
                status_code = response.status
                headers = response.headers
                raw = response.read()
        except HTTPError as error:
            status_code = error.code
            headers = error.headers
            raw = error.read()
            error.close()

        self.assertIn(
            "no-store",
            headers.get("Cache-Control", "").lower(),
        )

        data = (
            json.loads(raw.decode("utf-8"))
            if raw and "application/json" in headers.get(
                "Content-Type", ""
            )
            else {}
        )

        return status_code, data

    def create_conversation_and_messages(self):
        client = APIClient()
        client.credentials(
            HTTP_AUTHORIZATION=(
                f"Bearer {AccessToken.for_user(self.child)}"
            ),
        )

        response = client.post(
            reverse("messaging:adult-conversation-resolve"),
            {"adult_id": str(self.primary.pk)},
            format="json",
        )

        self.assertIn(response.status_code, (200, 201), response.data)
        conversation_id = response.data["id"]

        messages_url = reverse(
            "messaging:adult-conversation-messages",
            kwargs={"conversation_id": conversation_id},
        )

        for index in range(3):
            response = client.post(
                messages_url,
                {
                    "body": f"Mensaje M8 {index}",
                    "client_message_id": str(uuid.uuid4()),
                },
                format="json",
            )
            self.assertEqual(response.status_code, 201, response.data)

        return conversation_id

    def test_guardian_scope_and_revocation_over_http(self):
        path = self.list_url()

        for guardian in (self.primary, self.secondary):
            status_code, data = self.http_get(guardian, path)
            self.assertEqual(status_code, 200)
            self.assertEqual(data["results"], [])

        status_code, _ = self.http_get(self.outsider, path)
        self.assertEqual(status_code, 404)

        status_code, _ = self.http_get(self.child, path)
        self.assertEqual(status_code, 403)

        self.secondary_relationship.status = RelationshipStatus.REVOKED
        self.secondary_relationship.revoked_by = self.primary
        self.secondary_relationship.revoked_at = timezone.now()
        self.secondary_relationship.save(
            update_fields=["status", "revoked_by", "revoked_at"],
        )

        status_code, _ = self.http_get(self.secondary, path)
        self.assertEqual(status_code, 404)

    def test_real_http_messages_pagination_and_audit(self):
        conversation_id = self.create_conversation_and_messages()

        status_code, listing = self.http_get(
            self.secondary,
            self.list_url(),
        )
        self.assertEqual(status_code, 200)
        self.assertTrue(
            any(
                str(item["id"]) == str(conversation_id)
                for item in listing["results"]
            )
        )

        status_code, detail = self.http_get(
            self.secondary,
            self.detail_url(conversation_id),
        )
        self.assertEqual(status_code, 200)
        self.assertEqual(
            detail["counterpart_alias"],
            self.primary.alias,
        )

        audits_before = AuditEvent.objects.count()

        status_code, first_page = self.http_get(
            self.secondary,
            f"{self.messages_url(conversation_id)}?limit=2",
        )
        self.assertEqual(status_code, 200)
        self.assertEqual(
            [item["body"] for item in first_page["results"]],
            ["Mensaje M8 1", "Mensaje M8 2"],
        )
        self.assertTrue(first_page["has_more"])

        status_code, second_page = self.http_get(
            self.secondary,
            (
                f"{self.messages_url(conversation_id)}"
                f"?limit=2&before={first_page['next_cursor']}"
            ),
        )
        self.assertEqual(status_code, 200)
        self.assertEqual(
            [item["body"] for item in second_page["results"]],
            ["Mensaje M8 0"],
        )
        self.assertGreater(AuditEvent.objects.count(), audits_before)

    @override_settings(M45_SUPERVISION_API_ENABLED=False)
    def test_disabled_flag_is_distinguishable_over_http(self):
        status_code, data = self.http_get(
            self.primary,
            self.list_url(),
        )
        self.assertEqual(status_code, 403)
        self.assertEqual(
            data["error"]["code"],
            "feature_disabled",
        )
