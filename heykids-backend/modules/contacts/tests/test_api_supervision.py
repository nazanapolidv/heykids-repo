from unittest.mock import patch
from uuid import uuid4

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from rest_framework.exceptions import Throttled
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import AccessToken

from modules.accounts.models import User
from modules.contacts.api.throttling import ContactRateLimitUnavailable
from modules.contacts.models import (
    ContactApproval,
    ContactApprovalDecision,
    ContactBlockReason,
    ContactBlockStatus,
    ContactRelationship,
    ContactRelationshipStatus,
    ContactRequestStatus,
)
from modules.contacts.services import (
    block_contact,
    create_contact_request_by_alias,
    decide_contact_request,
    resolve_contact_block,
    revoke_contact_relationship,
)
from modules.families.models import (
    Family,
    FamilyMembership,
    FamilyStatus,
    GuardianRelationship,
    GuardianRole,
)


class GuardianSupervisionAPITests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.primary_a = User.objects.create_adult(
            email="supervision-primary-a@example.com",
            alias="supervision.primary.a",
            password="SecurePassword123!",
        )
        cls.secondary_a = User.objects.create_adult(
            email="supervision-secondary-a@example.com",
            alias="supervision.secondary.a",
            password="SecurePassword123!",
        )
        cls.primary_b = User.objects.create_adult(
            email="supervision-primary-b@example.com",
            alias="supervision.primary.b",
            password="SecurePassword123!",
        )
        cls.secondary_b = User.objects.create_adult(
            email="supervision-secondary-b@example.com",
            alias="supervision.secondary.b",
            password="SecurePassword123!",
        )
        cls.outsider = User.objects.create_adult(
            email="supervision-outsider@example.com",
            alias="supervision.outsider",
            password="SecurePassword123!",
        )

        cls.child_a = User.objects.create_child(
            alias="supervision.child.a",
        )
        cls.child_b = User.objects.create_child(
            alias="supervision.child.b",
        )

        cls.family_a = Family.objects.create(
            name="Supervision Family A",
            created_by=cls.primary_a,
        )
        cls.family_b = Family.objects.create(
            name="Supervision Family B",
            created_by=cls.primary_b,
        )

        for family, user in (
            (cls.family_a, cls.primary_a),
            (cls.family_a, cls.secondary_a),
            (cls.family_a, cls.child_a),
            (cls.family_b, cls.primary_b),
            (cls.family_b, cls.secondary_b),
            (cls.family_b, cls.child_b),
        ):
            FamilyMembership.objects.create(
                family=family,
                user=user,
            )

        GuardianRelationship.objects.create(
            family=cls.family_a,
            guardian=cls.primary_a,
            child=cls.child_a,
            role=GuardianRole.PRIMARY,
            created_by=cls.primary_a,
        )
        GuardianRelationship.objects.create(
            family=cls.family_a,
            guardian=cls.secondary_a,
            child=cls.child_a,
            role=GuardianRole.SECONDARY,
            created_by=cls.primary_a,
        )
        GuardianRelationship.objects.create(
            family=cls.family_b,
            guardian=cls.primary_b,
            child=cls.child_b,
            role=GuardianRole.PRIMARY,
            created_by=cls.primary_b,
        )
        GuardianRelationship.objects.create(
            family=cls.family_b,
            guardian=cls.secondary_b,
            child=cls.child_b,
            role=GuardianRole.SECONDARY,
            created_by=cls.primary_b,
        )

        cls.contact_request = create_contact_request_by_alias(
            requester=cls.child_a,
            alias=cls.child_b.alias,
        )

        approval_a = ContactApproval.objects.get(
            contact_request=cls.contact_request,
            child=cls.child_a,
        )
        approval_b = ContactApproval.objects.get(
            contact_request=cls.contact_request,
            child=cls.child_b,
        )

        decide_contact_request(
            guardian=cls.primary_a,
            approval_id=approval_a.pk,
            decision=ContactApprovalDecision.APPROVED,
        )
        decide_contact_request(
            guardian=cls.primary_b,
            approval_id=approval_b.pk,
            decision=ContactApprovalDecision.APPROVED,
        )

        cls.relationship = ContactRelationship.objects.get(
            source_request=cls.contact_request,
        )

        # Los motivos son distintos a propósito para comprobar
        # que cada familia ve únicamente el bloqueo iniciado
        # por su propio CHILD.
        cls.block_a = block_contact(
            blocker=cls.child_a,
            relationship_id=cls.relationship.pk,
            reason=ContactBlockReason.UNCOMFORTABLE,
        )
        cls.block_b = block_contact(
            blocker=cls.child_b,
            relationship_id=cls.relationship.pk,
            reason=ContactBlockReason.DO_NOT_KNOW_PERSON,
        )

    def setUp(self):
        self.client = APIClient()

        patcher = patch(
            "modules.contacts.api.throttling.consume_contact_quota"
        )
        self.consume_quota = patcher.start()
        self.addCleanup(patcher.stop)

    def _authenticate(self, user):
        self.client.credentials(
            HTTP_AUTHORIZATION=(
                f"Bearer {AccessToken.for_user(user)}"
            )
        )

    def _requests_url(self, child_id=None):
        return reverse(
            "contacts:child-requests",
            kwargs={
                "child_id": child_id or self.child_a.pk,
            },
        )

    def _relationships_url(self, child_id=None):
        return reverse(
            "contacts:child-relationships",
            kwargs={
                "child_id": child_id or self.child_a.pk,
            },
        )

    def _blocks_url(self, child_id=None):
        return reverse(
            "contacts:child-blocks",
            kwargs={
                "child_id": child_id or self.child_a.pk,
            },
        )

    def _assert_private(self, response):
        self.assertEqual(
            response["Cache-Control"],
            "no-store, no-cache, max-age=0",
        )
        self.assertEqual(
            response["Pragma"],
            "no-cache",
        )

    def test_supervision_001_primary_sees_request_history(self):
        self._authenticate(self.primary_a)

        response = self.client.get(
            self._requests_url()
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["count"], 1)

        item = response.data["results"][0]

        self.assertEqual(
            str(item["id"]),
            str(self.contact_request.pk),
        )
        self.assertEqual(
            item["other_alias"],
            self.child_b.alias,
        )
        self.assertEqual(item["direction"], "SENT")
        self.assertEqual(
            item["status"],
            ContactRequestStatus.APPROVED,
        )

        self.assertEqual(
            set(item),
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

    def test_supervision_002_counterpart_sees_received_direction(self):
        self._authenticate(self.primary_b)

        response = self.client.get(
            self._requests_url(self.child_b.pk)
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["count"], 1)

        item = response.data["results"][0]

        self.assertEqual(
            item["other_alias"],
            self.child_a.alias,
        )
        self.assertEqual(
            item["direction"],
            "RECEIVED",
        )

    def test_supervision_003_secondary_has_read_access(self):
        self._authenticate(self.secondary_a)

        for url in (
            self._requests_url(),
            self._relationships_url(),
            self._blocks_url(),
        ):
            with self.subTest(url=url):
                response = self.client.get(url)

                self.assertEqual(
                    response.status_code,
                    200,
                )
                self.assertEqual(
                    response.data["count"],
                    1,
                )
                self._assert_private(response)

    def test_supervision_004_relationship_history_includes_revoked(self):
        revoke_contact_relationship(
            guardian=self.primary_a,
            relationship_id=self.relationship.pk,
        )

        self._authenticate(self.primary_a)

        response = self.client.get(
            self._relationships_url()
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["count"], 1)

        item = response.data["results"][0]

        self.assertEqual(
            str(item["id"]),
            str(self.relationship.pk),
        )
        self.assertEqual(
            item["other_alias"],
            self.child_b.alias,
        )
        self.assertEqual(
            item["status"],
            ContactRelationshipStatus.REVOKED,
        )
        self.assertIsNotNone(item["revoked_at"])

        self.assertEqual(
            set(item),
            {
                "id",
                "other_alias",
                "status",
                "created_at",
                "updated_at",
                "revoked_at",
            },
        )

    def test_supervision_005_block_reason_is_private_to_own_side(self):
        self._authenticate(self.primary_a)

        response_a = self.client.get(
            self._blocks_url(self.child_a.pk)
        )

        self.assertEqual(response_a.status_code, 200)
        self.assertEqual(response_a.data["count"], 1)

        item_a = response_a.data["results"][0]

        self.assertEqual(
            str(item_a["id"]),
            str(self.block_a.pk),
        )
        self.assertEqual(
            item_a["blocked_alias"],
            self.child_b.alias,
        )
        self.assertEqual(
            item_a["reason"],
            ContactBlockReason.UNCOMFORTABLE,
        )

        self.assertFalse(
            any(
                str(item["id"]) == str(self.block_b.pk)
                for item in response_a.data["results"]
            )
        )

        self._authenticate(self.primary_b)

        response_b = self.client.get(
            self._blocks_url(self.child_b.pk)
        )

        self.assertEqual(response_b.status_code, 200)
        self.assertEqual(response_b.data["count"], 1)

        item_b = response_b.data["results"][0]

        self.assertEqual(
            str(item_b["id"]),
            str(self.block_b.pk),
        )
        self.assertEqual(
            item_b["reason"],
            ContactBlockReason.DO_NOT_KNOW_PERSON,
        )

        self.assertFalse(
            any(
                str(item["id"]) == str(self.block_a.pk)
                for item in response_b.data["results"]
            )
        )

    def test_supervision_006_resolved_block_remains_in_history(self):
        resolve_contact_block(
            guardian=self.primary_a,
            block_id=self.block_a.pk,
        )

        self._authenticate(self.primary_a)

        response = self.client.get(
            self._blocks_url()
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["count"], 1)

        item = response.data["results"][0]

        self.assertEqual(
            item["status"],
            ContactBlockStatus.RESOLVED,
        )
        self.assertIsNotNone(item["resolved_at"])

        self.assertEqual(
            set(item),
            {
                "id",
                "relationship_id",
                "blocked_alias",
                "reason",
                "status",
                "created_at",
                "updated_at",
                "resolved_at",
            },
        )

    def test_supervision_007_foreign_and_unknown_children_are_404(self):
        self._authenticate(self.primary_a)

        for child_id in (
            self.child_b.pk,
            uuid4(),
        ):
            for url_builder in (
                self._requests_url,
                self._relationships_url,
                self._blocks_url,
            ):
                with self.subTest(
                    child_id=child_id,
                    endpoint=url_builder.__name__,
                ):
                    response = self.client.get(
                        url_builder(child_id)
                    )

                    self.assertEqual(
                        response.status_code,
                        404,
                    )
                    self._assert_private(response)

    def test_supervision_008_unrelated_adult_gets_404(self):
        self._authenticate(self.outsider)

        for url in (
            self._requests_url(),
            self._relationships_url(),
            self._blocks_url(),
        ):
            with self.subTest(url=url):
                response = self.client.get(url)

                self.assertEqual(
                    response.status_code,
                    404,
                )
                self._assert_private(response)

    def test_supervision_009_inactive_child_history_remains_visible(self):
        User.objects.filter(
            pk=self.child_a.pk,
        ).update(
            is_active=False,
        )

        self._authenticate(self.primary_a)

        for url in (
            self._requests_url(),
            self._relationships_url(),
            self._blocks_url(),
        ):
            with self.subTest(url=url):
                response = self.client.get(url)

                self.assertEqual(
                    response.status_code,
                    200,
                )
                self.assertEqual(
                    response.data["count"],
                    1,
                )

    def test_supervision_010_archived_family_removes_scope(self):
        self.family_a.status = FamilyStatus.ARCHIVED
        self.family_a.archived_by = self.primary_a
        self.family_a.archived_at = timezone.now()
        self.family_a.save(
            update_fields=[
                "status",
                "archived_by",
                "archived_at",
                "updated_at",
            ]
        )

        self._authenticate(self.primary_a)

        for url in (
            self._requests_url(),
            self._relationships_url(),
            self._blocks_url(),
        ):
            with self.subTest(url=url):
                response = self.client.get(url)

                self.assertEqual(
                    response.status_code,
                    404,
                )
                self._assert_private(response)

    def test_supervision_011_authentication_and_role_enforcement(self):
        for url in (
            self._requests_url(),
            self._relationships_url(),
            self._blocks_url(),
        ):
            with self.subTest(url=url):
                self.client.credentials()

                anonymous = self.client.get(url)

                self.assertEqual(
                    anonymous.status_code,
                    401,
                )

                self._authenticate(self.child_a)

                child = self.client.get(url)

                self.assertEqual(
                    child.status_code,
                    403,
                )

                self._assert_private(anonymous)
                self._assert_private(child)

    def test_supervision_012_throttling_fails_closed(self):
        self._authenticate(self.primary_a)

        for url in (
            self._requests_url(),
            self._relationships_url(),
            self._blocks_url(),
        ):
            with self.subTest(url=url):
                self.consume_quota.reset_mock()
                self.consume_quota.side_effect = (
                    Throttled(wait=3)
                )

                response = self.client.get(
                    url,
                    REMOTE_ADDR="2001:db8::10",
                    HTTP_X_FORWARDED_FOR="203.0.113.7",
                )

                self.assertEqual(
                    response.status_code,
                    429,
                )
                self.consume_quota.assert_called_once_with(
                    scope="read",
                    user_id=self.primary_a.pk,
                    origin="2001:db8::10",
                )
                self._assert_private(response)

                self.consume_quota.side_effect = (
                    ContactRateLimitUnavailable()
                )

                unavailable = self.client.get(url)

                self.assertEqual(
                    unavailable.status_code,
                    503,
                )
                self._assert_private(unavailable)
