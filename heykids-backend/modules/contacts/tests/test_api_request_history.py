from unittest.mock import patch
from uuid import uuid4

from django.test import TestCase
from django.urls import reverse

from rest_framework.exceptions import Throttled
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import AccessToken

from modules.accounts.models import User
from modules.contacts.api.throttling import ContactRateLimitUnavailable
from modules.contacts.models import (
    ContactApproval,
    ContactApprovalDecision,
    ContactDiscoveryToken,
    ContactRelationship,
    ContactRelationshipStatus,
    ContactRequest,
    ContactRequestStatus,
    DiscoveryTokenStatus,
)
from modules.contacts.services import (
    cancel_contact_request,
    create_contact_request_by_alias,
    decide_contact_request,
    generate_discovery_token,
    revoke_contact_relationship,
)
from modules.contacts.tests.test_services import BlockContactTests
from modules.families.models import FamilyStatus


class ContactRequestHistoryAPITests(TestCase):
    @classmethod
    def setUpTestData(cls):
        BlockContactTests.setUpTestData.__func__(cls)

    def setUp(self):
        self.client = APIClient()
        self.sent_url = reverse("contacts:requests-sent")
        self.received_url = reverse("contacts:requests-received")

        patcher = patch(
            "modules.contacts.api.throttling.consume_contact_quota"
        )
        self.consume_quota = patcher.start()
        self.addCleanup(patcher.stop)

    def _authenticate(self, user):
        self.client.credentials(
            HTTP_AUTHORIZATION=f"Bearer {AccessToken.for_user(user)}"
        )

    def _cancel_url(self, request_id):
        return reverse(
            "contacts:request-cancel",
            kwargs={"request_id": request_id},
        )

    def _post_cancel(self, request_id, data=None, **kwargs):
        return self.client.post(
            self._cancel_url(request_id),
            {} if data is None else data,
            format="json",
            **kwargs,
        )

    def _allow_new_request(self):
        revoke_contact_relationship(
            guardian=self.primary_a,
            relationship_id=self.relationship.pk,
        )

    def _create_pending(self):
        return create_contact_request_by_alias(
            requester=self.child_a,
            alias=self.child_b.alias,
        )

    def _assert_private(self, response):
        self.assertEqual(
            response["Cache-Control"],
            "no-store, no-cache, max-age=0",
        )
        self.assertEqual(response["Pragma"], "no-cache")

    def test_history_001_sent_and_received_are_scoped(self):
        self._allow_new_request()
        contact_request = self._create_pending()

        self._authenticate(self.child_a)
        sent = self.client.get(self.sent_url)
        received = self.client.get(self.received_url)

        self.assertEqual(sent.status_code, 200)
        self.assertEqual(received.status_code, 200)

        sent_item = next(
            item for item in sent.data["results"]
            if str(item["id"]) == str(contact_request.pk)
        )
        self.assertEqual(
            sent_item["other_alias"],
            self.child_b.alias,
        )
        self.assertEqual(sent_item["direction"], "SENT")
        self.assertEqual(sent_item["status"], "PENDING")
        self.assertEqual(
            set(sent_item),
            {
                "id",
                "other_alias",
                "direction",
                "status",
                "created_at",
                "updated_at",
                "resolved_at",
            },
        )

        self.assertFalse(
            any(
                str(item["id"]) == str(contact_request.pk)
                for item in received.data["results"]
            )
        )

        self._authenticate(self.child_b)
        received = self.client.get(self.received_url)
        sent = self.client.get(self.sent_url)

        self.assertEqual(received.status_code, 200)
        self.assertEqual(sent.status_code, 200)

        received_item = next(
            item for item in received.data["results"]
            if str(item["id"]) == str(contact_request.pk)
        )
        self.assertEqual(
            received_item["other_alias"],
            self.child_a.alias,
        )
        self.assertEqual(received_item["direction"], "RECEIVED")

        self.assertFalse(
            any(
                str(item["id"]) == str(contact_request.pk)
                for item in sent.data["results"]
            )
        )

        self._assert_private(received)
        self._assert_private(sent)

    def test_history_002_pagination_is_fixed_and_stable(self):
        self._allow_new_request()

        # Generamos historial mediante los services reales.
        for _ in range(21):
            contact_request = self._create_pending()
            cancel_contact_request(
                requester=self.child_a,
                request_id=contact_request.pk,
            )

        expected = [
            str(pk)
            for pk in ContactRequest.objects.filter(
                requester=self.child_a,
            )
            .order_by("-created_at", "-pk")
            .values_list("pk", flat=True)
        ]

        self._authenticate(self.child_a)

        first = self.client.get(
            self.sent_url,
            {"page": 1, "page_size": 1000},
        )
        second = self.client.get(
            self.sent_url,
            {"page": 2},
        )

        self.assertEqual(first.status_code, 200)
        self.assertEqual(second.status_code, 200)
        self.assertEqual(first.data["count"], len(expected))
        self.assertEqual(len(first.data["results"]), 20)

        actual = [
            str(item["id"])
            for item in (
                list(first.data["results"])
                + list(second.data["results"])
            )
        ]

        self.assertEqual(actual, expected)
        self.assertEqual(len(actual), len(set(actual)))

    def test_history_003_cancel_preserves_approvals_and_qr(self):
        self._allow_new_request()

        token, raw_token = generate_discovery_token(
            child=self.child_b,
        )

        # La creación QR debe consumir el token.
        from modules.contacts.services import (
            create_contact_request_by_token,
        )

        contact_request = create_contact_request_by_token(
            requester=self.child_a,
            raw_token=raw_token,
        )

        # Una aprobación parental ya registrada debe conservarse.
        approval = ContactApproval.objects.get(
            contact_request=contact_request,
            child=self.child_a,
        )
        decide_contact_request(
            guardian=self.primary_a,
            approval_id=approval.pk,
            decision=ContactApprovalDecision.APPROVED,
        )

        self._authenticate(self.child_a)
        response = self._post_cancel(contact_request.pk)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["status"], "CANCELLED")
        self.assertEqual(response.data["direction"], "SENT")
        self.assertEqual(
            response.data["other_alias"],
            self.child_b.alias,
        )
        self.assertEqual(
            set(response.data),
            {
                "id",
                "other_alias",
                "direction",
                "status",
                "created_at",
                "updated_at",
                "resolved_at",
            },
        )
        self._assert_private(response)

        contact_request.refresh_from_db()
        self.assertEqual(
            contact_request.status,
            ContactRequestStatus.CANCELLED,
        )
        self.assertEqual(
            contact_request.resolved_by_id,
            self.child_a.pk,
        )
        self.assertIsNotNone(contact_request.resolved_at)

        approval.refresh_from_db()
        self.assertEqual(
            approval.decision,
            ContactApprovalDecision.APPROVED,
        )
        self.assertEqual(approval.decided_by_id, self.primary_a.pk)

        self.assertEqual(
            ContactApproval.objects.filter(
                contact_request=contact_request,
            ).count(),
            2,
        )

        token.refresh_from_db()
        self.assertEqual(token.status, DiscoveryTokenStatus.USED)
        self.assertEqual(token.used_by_id, self.child_a.pk)

        self.assertFalse(
            ContactRelationship.objects.filter(
                pair=contact_request.pair,
                status=ContactRelationshipStatus.ACTIVE,
            ).exists()
        )

    def test_history_004_foreign_and_unknown_cancel_are_404(self):
        self._allow_new_request()
        contact_request = self._create_pending()

        self._authenticate(self.child_b)

        foreign = self._post_cancel(contact_request.pk)
        unknown = self._post_cancel(uuid4())

        self.assertEqual(foreign.status_code, 404)
        self.assertEqual(unknown.status_code, 404)
        self.assertEqual(foreign.data, unknown.data)
        self._assert_private(foreign)

        contact_request.refresh_from_db()
        self.assertEqual(
            contact_request.status,
            ContactRequestStatus.PENDING,
        )

    def test_history_005_terminal_cancel_returns_409(self):
        self._allow_new_request()
        contact_request = self._create_pending()

        self._authenticate(self.child_a)

        first = self._post_cancel(contact_request.pk)
        second = self._post_cancel(contact_request.pk)

        self.assertEqual(first.status_code, 200)
        self.assertEqual(second.status_code, 409)
        self._assert_private(second)

        contact_request.refresh_from_db()
        self.assertEqual(
            contact_request.status,
            ContactRequestStatus.CANCELLED,
        )

    def test_history_006_cancel_allowed_without_valid_supervision(self):
        self._allow_new_request()
        contact_request = self._create_pending()

        self.family_a.status = FamilyStatus.ARCHIVED
        self.family_a.archived_by = self.primary_a
        self.family_a.archived_at = __import__(
            "django.utils.timezone",
            fromlist=["now"],
        ).now()
        self.family_a.save(
            update_fields=[
                "status",
                "archived_by",
                "archived_at",
                "updated_at",
            ]
        )

        self._authenticate(self.child_a)

        response = self._post_cancel(contact_request.pk)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["status"], "CANCELLED")

        contact_request.refresh_from_db()
        self.assertEqual(
            contact_request.status,
            ContactRequestStatus.CANCELLED,
        )

    def test_history_007_authentication_and_roles(self):
        self._allow_new_request()
        contact_request = self._create_pending()

        endpoints = (
            ("get", self.sent_url),
            ("get", self.received_url),
            ("post", self._cancel_url(contact_request.pk)),
        )

        for method, url in endpoints:
            with self.subTest(method=method, url=url):
                self.client.credentials()
                anonymous = getattr(self.client, method)(url)
                self.assertEqual(anonymous.status_code, 401)

                self._authenticate(self.primary_a)
                adult = getattr(self.client, method)(url)
                self.assertEqual(adult.status_code, 403)

                self._assert_private(anonymous)
                self._assert_private(adult)

        self._authenticate(self.child_a)
        User.objects.filter(pk=self.child_a.pk).update(
            is_active=False,
        )

        inactive = self._post_cancel(contact_request.pk)
        self.assertEqual(inactive.status_code, 401)

        contact_request.refresh_from_db()
        self.assertEqual(
            contact_request.status,
            ContactRequestStatus.PENDING,
        )

    def test_history_008_cancel_rejects_unexpected_payload(self):
        self._allow_new_request()
        contact_request = self._create_pending()
        self._authenticate(self.child_a)

        response = self._post_cancel(
            contact_request.pk,
            {
                "status": "APPROVED",
                "resolved_by": str(self.primary_a.pk),
            },
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn("non_field_errors", response.data)

        contact_request.refresh_from_db()
        self.assertEqual(
            contact_request.status,
            ContactRequestStatus.PENDING,
        )

    def test_history_009_throttling_fails_closed(self):
        self._allow_new_request()
        contact_request = self._create_pending()
        self._authenticate(self.child_a)

        for url, scope, method in (
            (self.sent_url, "read", "get"),
            (self.received_url, "read", "get"),
            (self._cancel_url(contact_request.pk), "mutation", "post"),
        ):
            with self.subTest(scope=scope, url=url):
                self.consume_quota.reset_mock()
                self.consume_quota.side_effect = Throttled(wait=3)

                response = getattr(self.client, method)(
                    url,
                    REMOTE_ADDR="2001:db8::10",
                    HTTP_X_FORWARDED_FOR="203.0.113.7",
                )

                self.assertEqual(response.status_code, 429)
                self.consume_quota.assert_called_once_with(
                    scope=scope,
                    user_id=self.child_a.pk,
                    origin="2001:db8::10",
                )
                self._assert_private(response)

                self.consume_quota.side_effect = (
                    ContactRateLimitUnavailable()
                )

                unavailable = getattr(self.client, method)(url)
                self.assertEqual(unavailable.status_code, 503)
                self._assert_private(unavailable)

        contact_request.refresh_from_db()
        self.assertEqual(
            contact_request.status,
            ContactRequestStatus.PENDING,
        )
