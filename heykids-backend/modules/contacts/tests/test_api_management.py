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
    ContactBlock,
    ContactBlockReason,
    ContactBlockStatus,
    ContactRelationship,
    ContactRelationshipStatus,
    ContactRequestStatus,
)
from modules.contacts.services import (
    block_contact,
    can_communicate,
    create_contact_request_by_alias,
    decide_contact_request,
    revoke_contact_relationship,
)
from modules.families.models import (
    Family,
    FamilyMembership,
    GuardianRelationship,
    GuardianRole,
)


class ContactManagementAPITests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.primary_a = User.objects.create_adult(
            email="management-primary-a@example.com",
            alias="management.primary.a",
            password="SecurePassword123!",
        )
        cls.secondary_a = User.objects.create_adult(
            email="management-secondary-a@example.com",
            alias="management.secondary.a",
            password="SecurePassword123!",
        )
        cls.primary_b = User.objects.create_adult(
            email="management-primary-b@example.com",
            alias="management.primary.b",
            password="SecurePassword123!",
        )
        cls.secondary_b = User.objects.create_adult(
            email="management-secondary-b@example.com",
            alias="management.secondary.b",
            password="SecurePassword123!",
        )
        cls.outsider = User.objects.create_adult(
            email="management-outsider@example.com",
            alias="management.outsider",
            password="SecurePassword123!",
        )

        cls.child_a = User.objects.create_child(
            alias="management.child.a",
        )
        cls.child_b = User.objects.create_child(
            alias="management.child.b",
        )

        cls.family_a = Family.objects.create(
            name="Management Family A",
            created_by=cls.primary_a,
        )
        cls.family_b = Family.objects.create(
            name="Management Family B",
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

    def _resolve_url(self, block_id):
        return reverse(
            "contacts:block-resolve",
            kwargs={"block_id": block_id},
        )

    def _revoke_url(self, relationship_id=None):
        return reverse(
            "contacts:relationship-revoke",
            kwargs={
                "relationship_id": (
                    relationship_id
                    or self.relationship.pk
                ),
            },
        )

    def _post(self, url, data=None, **kwargs):
        return self.client.post(
            url,
            {} if data is None else data,
            format="json",
            **kwargs,
        )

    def _create_block_a(self):
        return block_contact(
            blocker=self.child_a,
            relationship_id=self.relationship.pk,
            reason=ContactBlockReason.UNCOMFORTABLE,
        )

    def _create_block_b(self):
        return block_contact(
            blocker=self.child_b,
            relationship_id=self.relationship.pk,
            reason=ContactBlockReason.DO_NOT_KNOW_PERSON,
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

    def test_management_001_primary_resolves_own_child_block(self):
        block = self._create_block_a()

        self.assertFalse(
            can_communicate(
                child_a=self.child_a,
                child_b=self.child_b,
            )
        )

        self._authenticate(self.primary_a)

        response = self._post(
            self._resolve_url(block.pk)
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            str(response.data["id"]),
            str(block.pk),
        )
        self.assertEqual(
            response.data["status"],
            ContactBlockStatus.RESOLVED,
        )
        self.assertIsNotNone(
            response.data["resolved_at"]
        )
        self.assertEqual(
            set(response.data),
            {
                "id",
                "status",
                "resolved_at",
            },
        )
        self._assert_private(response)

        block.refresh_from_db()
        self.relationship.refresh_from_db()

        self.assertEqual(
            block.status,
            ContactBlockStatus.RESOLVED,
        )
        self.assertEqual(
            block.resolved_by_id,
            self.primary_a.pk,
        )
        self.assertIsNotNone(block.resolved_at)

        self.assertEqual(
            self.relationship.status,
            ContactRelationshipStatus.ACTIVE,
        )

        self.assertTrue(
            can_communicate(
                child_a=self.child_a,
                child_b=self.child_b,
            )
        )

    def test_management_002_secondary_cannot_resolve_block(self):
        block = self._create_block_a()

        self._authenticate(self.secondary_a)

        response = self._post(
            self._resolve_url(block.pk)
        )

        self.assertEqual(response.status_code, 403)
        self._assert_private(response)

        block.refresh_from_db()

        self.assertEqual(
            block.status,
            ContactBlockStatus.ACTIVE,
        )
        self.assertIsNone(block.resolved_by_id)
        self.assertIsNone(block.resolved_at)

    def test_management_003_other_family_and_outsider_cannot_resolve(self):
        block = self._create_block_a()

        responses = []

        for guardian in (
            self.primary_b,
            self.outsider,
        ):
            with self.subTest(guardian=guardian.pk):
                self._authenticate(guardian)

                response = self._post(
                    self._resolve_url(block.pk)
                )

                self.assertEqual(
                    response.status_code,
                    404,
                )
                self._assert_private(response)
                responses.append(response.data)

        self.assertEqual(
            responses[0],
            responses[1],
        )

        block.refresh_from_db()
        self.assertEqual(
            block.status,
            ContactBlockStatus.ACTIVE,
        )

    def test_management_004_repeated_block_resolution_conflicts(self):
        block = self._create_block_a()

        self._authenticate(self.primary_a)

        first = self._post(
            self._resolve_url(block.pk)
        )
        second = self._post(
            self._resolve_url(block.pk)
        )

        self.assertEqual(first.status_code, 200)
        self.assertEqual(second.status_code, 409)
        self._assert_private(second)

        block.refresh_from_db()
        self.assertEqual(
            block.status,
            ContactBlockStatus.RESOLVED,
        )

    def test_management_005_block_can_be_resolved_after_relationship_revocation(
        self,
    ):
        block = self._create_block_a()

        revoke_contact_relationship(
            guardian=self.primary_a,
            relationship_id=self.relationship.pk,
        )

        self.relationship.refresh_from_db()
        self.assertEqual(
            self.relationship.status,
            ContactRelationshipStatus.REVOKED,
        )

        self._authenticate(self.primary_a)

        response = self._post(
            self._resolve_url(block.pk)
        )

        self.assertEqual(response.status_code, 200)

        block.refresh_from_db()
        self.relationship.refresh_from_db()

        self.assertEqual(
            block.status,
            ContactBlockStatus.RESOLVED,
        )
        self.assertEqual(
            self.relationship.status,
            ContactRelationshipStatus.REVOKED,
        )

    def test_management_006_resolving_one_block_does_not_resolve_reciprocal(
        self,
    ):
        block_a = self._create_block_a()
        block_b = self._create_block_b()

        self._authenticate(self.primary_a)

        response = self._post(
            self._resolve_url(block_a.pk)
        )

        self.assertEqual(response.status_code, 200)

        block_a.refresh_from_db()
        block_b.refresh_from_db()

        self.assertEqual(
            block_a.status,
            ContactBlockStatus.RESOLVED,
        )
        self.assertEqual(
            block_b.status,
            ContactBlockStatus.ACTIVE,
        )

        self.assertFalse(
            can_communicate(
                child_a=self.child_a,
                child_b=self.child_b,
            )
        )

    def test_management_007_primary_revokes_relationship_without_erasing_history(
        self,
    ):
        block = self._create_block_a()

        self._authenticate(self.primary_a)

        response = self._post(
            self._revoke_url()
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            str(response.data["id"]),
            str(self.relationship.pk),
        )
        self.assertEqual(
            response.data["status"],
            ContactRelationshipStatus.REVOKED,
        )
        self.assertIsNotNone(
            response.data["revoked_at"]
        )
        self.assertEqual(
            set(response.data),
            {
                "id",
                "status",
                "revoked_at",
            },
        )
        self._assert_private(response)

        self.relationship.refresh_from_db()
        self.contact_request.refresh_from_db()
        block.refresh_from_db()

        self.assertEqual(
            self.relationship.status,
            ContactRelationshipStatus.REVOKED,
        )
        self.assertEqual(
            self.relationship.revoked_by_id,
            self.primary_a.pk,
        )

        self.assertEqual(
            self.contact_request.status,
            ContactRequestStatus.APPROVED,
        )

        self.assertEqual(
            block.status,
            ContactBlockStatus.ACTIVE,
        )

        self.assertFalse(
            can_communicate(
                child_a=self.child_a,
                child_b=self.child_b,
            )
        )

    def test_management_008_primary_from_either_side_can_revoke(self):
        self._authenticate(self.primary_b)

        response = self._post(
            self._revoke_url()
        )

        self.assertEqual(response.status_code, 200)

        self.relationship.refresh_from_db()

        self.assertEqual(
            self.relationship.status,
            ContactRelationshipStatus.REVOKED,
        )
        self.assertEqual(
            self.relationship.revoked_by_id,
            self.primary_b.pk,
        )

    def test_management_009_secondary_and_outsider_cannot_revoke(self):
        responses = []

        for guardian in (
            self.secondary_a,
            self.outsider,
        ):
            with self.subTest(guardian=guardian.pk):
                self._authenticate(guardian)

                response = self._post(
                    self._revoke_url()
                )

                # El service deliberadamente no revela si
                # una relación existe fuera de autoridad PRIMARY.
                self.assertEqual(
                    response.status_code,
                    404,
                )
                self._assert_private(response)
                responses.append(response.data)

        self.assertEqual(
            responses[0],
            responses[1],
        )

        self.relationship.refresh_from_db()
        self.assertEqual(
            self.relationship.status,
            ContactRelationshipStatus.ACTIVE,
        )

    def test_management_010_repeated_revocation_conflicts(self):
        self._authenticate(self.primary_a)

        first = self._post(
            self._revoke_url()
        )
        second = self._post(
            self._revoke_url()
        )

        self.assertEqual(first.status_code, 200)
        self.assertEqual(second.status_code, 409)
        self._assert_private(second)

        self.relationship.refresh_from_db()
        self.assertEqual(
            self.relationship.status,
            ContactRelationshipStatus.REVOKED,
        )

    def test_management_011_unknown_resources_are_404(self):
        self._authenticate(self.primary_a)

        unknown_block = self._post(
            self._resolve_url(uuid4())
        )
        unknown_relationship = self._post(
            self._revoke_url(uuid4())
        )

        self.assertEqual(
            unknown_block.status_code,
            404,
        )
        self.assertEqual(
            unknown_relationship.status_code,
            404,
        )

        self._assert_private(unknown_block)
        self._assert_private(unknown_relationship)

    def test_management_012_unexpected_payload_is_rejected(self):
        block = self._create_block_a()

        self._authenticate(self.primary_a)

        with patch(
            "modules.contacts.api.views.resolve_contact_block"
        ) as resolve:
            response = self._post(
                self._resolve_url(block.pk),
                {"status": "RESOLVED"},
            )

        self.assertEqual(response.status_code, 400)
        resolve.assert_not_called()

        with patch(
            "modules.contacts.api.views.revoke_contact_relationship"
        ) as revoke:
            response = self._post(
                self._revoke_url(),
                {"reason": "manual"},
            )

        self.assertEqual(response.status_code, 400)
        revoke.assert_not_called()

        block.refresh_from_db()
        self.relationship.refresh_from_db()

        self.assertEqual(
            block.status,
            ContactBlockStatus.ACTIVE,
        )
        self.assertEqual(
            self.relationship.status,
            ContactRelationshipStatus.ACTIVE,
        )

    def test_management_013_authentication_roles_and_inactive_adult(self):
        block = self._create_block_a()

        urls = (
            self._resolve_url(block.pk),
            self._revoke_url(),
        )

        for url in urls:
            with self.subTest(url=url):
                self.client.credentials()

                anonymous = self._post(url)

                self.assertEqual(
                    anonymous.status_code,
                    401,
                )
                self._assert_private(anonymous)

                self._authenticate(self.child_a)

                child = self._post(url)

                self.assertEqual(
                    child.status_code,
                    403,
                )
                self._assert_private(child)

        self._authenticate(self.primary_a)

        User.objects.filter(
            pk=self.primary_a.pk,
        ).update(
            is_active=False,
        )

        inactive = self._post(
            self._resolve_url(block.pk)
        )

        self.assertEqual(
            inactive.status_code,
            401,
        )
        self._assert_private(inactive)

        block.refresh_from_db()
        self.relationship.refresh_from_db()

        self.assertEqual(
            block.status,
            ContactBlockStatus.ACTIVE,
        )
        self.assertEqual(
            self.relationship.status,
            ContactRelationshipStatus.ACTIVE,
        )

    def test_management_014_throttling_fails_closed(self):
        block = self._create_block_a()

        self._authenticate(self.primary_a)

        cases = (
            self._resolve_url(block.pk),
            self._revoke_url(),
        )

        for url in cases:
            with self.subTest(url=url):
                self.consume_quota.reset_mock()
                self.consume_quota.side_effect = (
                    Throttled(wait=3)
                )

                with (
                    patch(
                        "modules.contacts.api.views."
                        "resolve_contact_block"
                    ) as resolve,
                    patch(
                        "modules.contacts.api.views."
                        "revoke_contact_relationship"
                    ) as revoke,
                ):
                    response = self._post(
                        url,
                        REMOTE_ADDR="2001:db8::10",
                        HTTP_X_FORWARDED_FOR="203.0.113.7",
                    )

                self.assertEqual(
                    response.status_code,
                    429,
                )
                self.consume_quota.assert_called_once_with(
                    scope="mutation",
                    user_id=self.primary_a.pk,
                    origin="2001:db8::10",
                )
                resolve.assert_not_called()
                revoke.assert_not_called()
                self._assert_private(response)

                self.consume_quota.side_effect = (
                    ContactRateLimitUnavailable()
                )

                unavailable = self._post(url)

                self.assertEqual(
                    unavailable.status_code,
                    503,
                )
                self._assert_private(unavailable)

        block.refresh_from_db()
        self.relationship.refresh_from_db()

        self.assertEqual(
            block.status,
            ContactBlockStatus.ACTIVE,
        )
        self.assertEqual(
            self.relationship.status,
            ContactRelationshipStatus.ACTIVE,
        )
