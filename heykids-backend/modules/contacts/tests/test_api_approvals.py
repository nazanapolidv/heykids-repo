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
    ContactRelationship,
    ContactRelationshipStatus,
    ContactRequestStatus,
)
from modules.contacts.services import create_contact_request_by_alias
from modules.families.models import (
    Family,
    FamilyMembership,
    GuardianRelationship,
    GuardianRole,
)


class ContactApprovalAPITests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.primary_a = User.objects.create_adult(
            email="approval-api-primary-a@example.com",
            alias="approval.api.primary.a",
            password="SecurePassword123!",
        )
        cls.secondary_a = User.objects.create_adult(
            email="approval-api-secondary-a@example.com",
            alias="approval.api.secondary.a",
            password="SecurePassword123!",
        )
        cls.primary_b = User.objects.create_adult(
            email="approval-api-primary-b@example.com",
            alias="approval.api.primary.b",
            password="SecurePassword123!",
        )
        cls.secondary_b = User.objects.create_adult(
            email="approval-api-secondary-b@example.com",
            alias="approval.api.secondary.b",
            password="SecurePassword123!",
        )
        cls.outsider = User.objects.create_adult(
            email="approval-api-outsider@example.com",
            alias="approval.api.outsider",
            password="SecurePassword123!",
        )

        cls.child_a = User.objects.create_child(
            alias="approval.api.child.a",
        )
        cls.child_b = User.objects.create_child(
            alias="approval.api.child.b",
        )

        cls.family_a = Family.objects.create(
            name="Approval API Family A",
            created_by=cls.primary_a,
        )
        cls.family_b = Family.objects.create(
            name="Approval API Family B",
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

        cls.primary_relationship_a = (
            GuardianRelationship.objects.create(
                family=cls.family_a,
                guardian=cls.primary_a,
                child=cls.child_a,
                role=GuardianRole.PRIMARY,
                created_by=cls.primary_a,
            )
        )
        cls.secondary_relationship_a = (
            GuardianRelationship.objects.create(
                family=cls.family_a,
                guardian=cls.secondary_a,
                child=cls.child_a,
                role=GuardianRole.SECONDARY,
                created_by=cls.primary_a,
            )
        )

        cls.primary_relationship_b = (
            GuardianRelationship.objects.create(
                family=cls.family_b,
                guardian=cls.primary_b,
                child=cls.child_b,
                role=GuardianRole.PRIMARY,
                created_by=cls.primary_b,
            )
        )
        cls.secondary_relationship_b = (
            GuardianRelationship.objects.create(
                family=cls.family_b,
                guardian=cls.secondary_b,
                child=cls.child_b,
                role=GuardianRole.SECONDARY,
                created_by=cls.primary_b,
            )
        )

        cls.contact_request = create_contact_request_by_alias(
            requester=cls.child_a,
            alias=cls.child_b.alias,
        )

        cls.approval_a = ContactApproval.objects.get(
            contact_request=cls.contact_request,
            child=cls.child_a,
        )
        cls.approval_b = ContactApproval.objects.get(
            contact_request=cls.contact_request,
            child=cls.child_b,
        )

    def setUp(self):
        self.client = APIClient()
        self.pending_url = reverse(
            "contacts:approvals-pending"
        )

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

    def _approve_url(self, approval_id):
        return reverse(
            "contacts:approval-approve",
            kwargs={"approval_id": approval_id},
        )

    def _reject_url(self, approval_id):
        return reverse(
            "contacts:approval-reject",
            kwargs={"approval_id": approval_id},
        )

    def _post(self, url, data=None, **kwargs):
        return self.client.post(
            url,
            {} if data is None else data,
            format="json",
            **kwargs,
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

    def test_approval_001_primary_lists_only_own_actionable_approval(self):
        self._authenticate(self.primary_a)

        response = self.client.get(self.pending_url)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["count"], 1)
        self.assertEqual(len(response.data["results"]), 1)

        item = response.data["results"][0]

        self.assertEqual(
            str(item["id"]),
            str(self.approval_a.pk),
        )
        self.assertEqual(
            str(item["request_id"]),
            str(self.contact_request.pk),
        )
        self.assertEqual(
            item["child_alias"],
            self.child_a.alias,
        )
        self.assertEqual(
            item["other_alias"],
            self.child_b.alias,
        )
        self.assertEqual(item["direction"], "SENT")
        self.assertEqual(
            item["decision"],
            ContactApprovalDecision.PENDING,
        )
        self.assertEqual(
            item["request_status"],
            ContactRequestStatus.PENDING,
        )

        self.assertEqual(
            set(item),
            {
                "id",
                "request_id",
                "child_alias",
                "other_alias",
                "direction",
                "decision",
                "request_status",
                "created_at",
                "decided_at",
            },
        )

        self._assert_private(response)

    def test_approval_002_secondary_and_outsider_have_no_actionable_list(self):
        for guardian in (
            self.secondary_a,
            self.outsider,
        ):
            with self.subTest(guardian=guardian.pk):
                self._authenticate(guardian)

                response = self.client.get(
                    self.pending_url
                )

                self.assertEqual(
                    response.status_code,
                    200,
                )
                self.assertEqual(
                    response.data["count"],
                    0,
                )
                self.assertEqual(
                    response.data["results"],
                    [],
                )

    def test_approval_003_first_approval_keeps_request_pending(self):
        self._authenticate(self.primary_a)

        response = self._post(
            self._approve_url(self.approval_a.pk)
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.data["decision"],
            ContactApprovalDecision.APPROVED,
        )
        self.assertEqual(
            response.data["request_status"],
            ContactRequestStatus.PENDING,
        )
        self._assert_private(response)

        self.approval_a.refresh_from_db()
        self.contact_request.refresh_from_db()

        self.assertEqual(
            self.approval_a.decision,
            ContactApprovalDecision.APPROVED,
        )
        self.assertEqual(
            self.approval_a.decided_by_id,
            self.primary_a.pk,
        )
        self.assertEqual(
            self.contact_request.status,
            ContactRequestStatus.PENDING,
        )

        self.assertFalse(
            ContactRelationship.objects.filter(
                pair=self.contact_request.pair,
                status=ContactRelationshipStatus.ACTIVE,
            ).exists()
        )

    def test_approval_004_second_approval_activates_relationship(self):
        self._authenticate(self.primary_a)

        first = self._post(
            self._approve_url(self.approval_a.pk)
        )
        self.assertEqual(first.status_code, 200)

        self._authenticate(self.primary_b)

        second = self._post(
            self._approve_url(self.approval_b.pk)
        )

        self.assertEqual(second.status_code, 200)
        self.assertEqual(
            second.data["decision"],
            ContactApprovalDecision.APPROVED,
        )
        self.assertEqual(
            second.data["request_status"],
            ContactRequestStatus.APPROVED,
        )

        self.contact_request.refresh_from_db()
        self.assertEqual(
            self.contact_request.status,
            ContactRequestStatus.APPROVED,
        )
        self.assertIsNotNone(
            self.contact_request.resolved_at
        )
        self.assertEqual(
            self.contact_request.resolved_by_id,
            self.primary_b.pk,
        )

        relationship = ContactRelationship.objects.get(
            pair=self.contact_request.pair,
            status=ContactRelationshipStatus.ACTIVE,
        )
        self.assertEqual(
            relationship.source_request_id,
            self.contact_request.pk,
        )

        self.assertEqual(
            ContactRelationship.objects.filter(
                pair=self.contact_request.pair,
                status=ContactRelationshipStatus.ACTIVE,
            ).count(),
            1,
        )

    def test_approval_005_rejection_is_terminal_without_relationship(self):
        self._authenticate(self.primary_a)

        response = self._post(
            self._reject_url(self.approval_a.pk)
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.data["decision"],
            ContactApprovalDecision.REJECTED,
        )
        self.assertEqual(
            response.data["request_status"],
            ContactRequestStatus.REJECTED,
        )

        self.contact_request.refresh_from_db()
        self.approval_a.refresh_from_db()
        self.approval_b.refresh_from_db()

        self.assertEqual(
            self.contact_request.status,
            ContactRequestStatus.REJECTED,
        )
        self.assertEqual(
            self.approval_a.decision,
            ContactApprovalDecision.REJECTED,
        )

        # La aprobación de la contraparte permanece como
        # historial, pero deja de ser accionable porque la
        # solicitud ya es terminal.
        self.assertEqual(
            self.approval_b.decision,
            ContactApprovalDecision.PENDING,
        )

        self.assertFalse(
            ContactRelationship.objects.filter(
                pair=self.contact_request.pair,
                status=ContactRelationshipStatus.ACTIVE,
            ).exists()
        )

        self._authenticate(self.primary_b)
        pending = self.client.get(self.pending_url)

        self.assertEqual(pending.status_code, 200)
        self.assertEqual(pending.data["count"], 0)

    def test_approval_006_secondary_can_see_scope_but_cannot_decide(self):
        self._authenticate(self.secondary_a)

        response = self._post(
            self._approve_url(self.approval_a.pk)
        )

        self.assertEqual(response.status_code, 403)
        self._assert_private(response)

        self.approval_a.refresh_from_db()
        self.contact_request.refresh_from_db()

        self.assertEqual(
            self.approval_a.decision,
            ContactApprovalDecision.PENDING,
        )
        self.assertEqual(
            self.contact_request.status,
            ContactRequestStatus.PENDING,
        )

    def test_approval_007_foreign_and_unknown_approvals_are_404(self):
        self._authenticate(self.primary_a)

        foreign = self._post(
            self._approve_url(self.approval_b.pk)
        )
        unknown = self._post(
            self._approve_url(uuid4())
        )

        self.assertEqual(foreign.status_code, 404)
        self.assertEqual(unknown.status_code, 404)
        self.assertEqual(
            foreign.data,
            unknown.data,
        )
        self._assert_private(foreign)
        self._assert_private(unknown)

        self.approval_b.refresh_from_db()
        self.assertEqual(
            self.approval_b.decision,
            ContactApprovalDecision.PENDING,
        )

    def test_approval_008_repeated_decision_returns_conflict(self):
        self._authenticate(self.primary_a)

        first = self._post(
            self._approve_url(self.approval_a.pk)
        )
        second = self._post(
            self._approve_url(self.approval_a.pk)
        )

        self.assertEqual(first.status_code, 200)
        self.assertEqual(second.status_code, 409)
        self._assert_private(second)

        self.approval_a.refresh_from_db()
        self.assertEqual(
            self.approval_a.decision,
            ContactApprovalDecision.APPROVED,
        )

    def test_approval_009_current_primary_changes_authority(self):
        # Simula un cambio válido de PRIMARY dentro de la
        # estructura familiar ya preparada por el fixture.
        self.primary_relationship_a.role = (
            GuardianRole.SECONDARY
        )
        self.primary_relationship_a.save(
            update_fields=["role", "updated_at"],
        )

        self.secondary_relationship_a.role = (
            GuardianRole.PRIMARY
        )
        self.secondary_relationship_a.save(
            update_fields=["role", "updated_at"],
        )

        # El PRIMARY anterior conserva alcance de lectura
        # como SECONDARY, pero ya no autoridad de decisión.
        self._authenticate(self.primary_a)

        old_primary = self._post(
            self._approve_url(self.approval_a.pk)
        )
        self.assertEqual(old_primary.status_code, 403)

        self.approval_a.refresh_from_db()
        self.assertEqual(
            self.approval_a.decision,
            ContactApprovalDecision.PENDING,
        )

        # El nuevo PRIMARY puede decidir sobre la misma
        # aprobación pendiente.
        self._authenticate(self.secondary_a)

        new_primary = self._post(
            self._approve_url(self.approval_a.pk)
        )

        self.assertEqual(new_primary.status_code, 200)
        self.assertEqual(
            new_primary.data["decision"],
            ContactApprovalDecision.APPROVED,
        )

        self.approval_a.refresh_from_db()
        self.assertEqual(
            self.approval_a.decided_by_id,
            self.secondary_a.pk,
        )

    def test_approval_010_inactive_child_prevents_decision(self):
        User.objects.filter(
            pk=self.child_a.pk,
        ).update(
            is_active=False,
        )

        self._authenticate(self.primary_a)

        # El historial puede seguir siendo visible, pero la
        # transición de autorización debe fallar cerrada.
        response = self._post(
            self._approve_url(self.approval_a.pk)
        )

        self.assertEqual(response.status_code, 403)

        self.approval_a.refresh_from_db()
        self.contact_request.refresh_from_db()

        self.assertEqual(
            self.approval_a.decision,
            ContactApprovalDecision.PENDING,
        )
        self.assertEqual(
            self.contact_request.status,
            ContactRequestStatus.PENDING,
        )

    def test_approval_011_authentication_and_roles(self):
        endpoints = (
            ("get", self.pending_url),
            (
                "post",
                self._approve_url(self.approval_a.pk),
            ),
            (
                "post",
                self._reject_url(self.approval_a.pk),
            ),
        )

        for method, url in endpoints:
            with self.subTest(method=method, url=url):
                self.client.credentials()

                anonymous = getattr(
                    self.client,
                    method,
                )(url)

                self.assertEqual(
                    anonymous.status_code,
                    401,
                )
                self._assert_private(anonymous)

                self._authenticate(self.child_a)

                child = getattr(
                    self.client,
                    method,
                )(url)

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
            self._approve_url(self.approval_a.pk)
        )

        self.assertEqual(
            inactive.status_code,
            401,
        )

    def test_approval_012_rejects_unexpected_payload(self):
        self._authenticate(self.primary_a)

        with patch(
            "modules.contacts.api.views.decide_contact_request"
        ) as decide:
            response = self._post(
                self._approve_url(self.approval_a.pk),
                {
                    "decision": "APPROVED",
                    "child_id": str(self.child_a.pk),
                },
            )

        self.assertEqual(response.status_code, 400)
        self.assertIn(
            "non_field_errors",
            response.data,
        )
        decide.assert_not_called()

        self.approval_a.refresh_from_db()
        self.assertEqual(
            self.approval_a.decision,
            ContactApprovalDecision.PENDING,
        )

    def test_approval_013_throttling_fails_closed(self):
        self._authenticate(self.primary_a)

        cases = (
            (
                "get",
                self.pending_url,
                "read",
            ),
            (
                "post",
                self._approve_url(self.approval_a.pk),
                "decision",
            ),
        )

        for method, url, scope in cases:
            with self.subTest(scope=scope):
                self.consume_quota.reset_mock()
                self.consume_quota.side_effect = (
                    Throttled(wait=3)
                )

                with patch(
                    "modules.contacts.api.views."
                    "decide_contact_request"
                ) as decide:
                    response = getattr(
                        self.client,
                        method,
                    )(
                        url,
                        REMOTE_ADDR="2001:db8::10",
                        HTTP_X_FORWARDED_FOR="203.0.113.7",
                    )

                self.assertEqual(
                    response.status_code,
                    429,
                )
                self.consume_quota.assert_called_once_with(
                    scope=scope,
                    user_id=self.primary_a.pk,
                    origin="2001:db8::10",
                )
                decide.assert_not_called()
                self._assert_private(response)

                self.consume_quota.side_effect = (
                    ContactRateLimitUnavailable()
                )

                unavailable = getattr(
                    self.client,
                    method,
                )(url)

                self.assertEqual(
                    unavailable.status_code,
                    503,
                )
                self._assert_private(unavailable)

        self.approval_a.refresh_from_db()
        self.assertEqual(
            self.approval_a.decision,
            ContactApprovalDecision.PENDING,
        )
