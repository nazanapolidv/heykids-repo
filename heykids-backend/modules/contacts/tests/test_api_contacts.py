from unittest.mock import patch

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
)
from modules.contacts.services import (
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


class ContactListAndBlockAPITests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.primary_a = User.objects.create_adult(
            email="contacts-api-primary-a@example.com",
            alias="contacts.api.primary.a",
            password="SecurePassword123!",
        )
        cls.primary_b = User.objects.create_adult(
            email="contacts-api-primary-b@example.com",
            alias="contacts.api.primary.b",
            password="SecurePassword123!",
        )

        cls.child_a = User.objects.create_child(
            alias="contacts.api.child.a",
        )
        cls.child_b = User.objects.create_child(
            alias="contacts.api.child.b",
        )

        cls.family_a = Family.objects.create(
            name="Contacts API Family A",
            created_by=cls.primary_a,
        )
        cls.family_b = Family.objects.create(
            name="Contacts API Family B",
            created_by=cls.primary_b,
        )

        for family, user in (
            (cls.family_a, cls.primary_a),
            (cls.family_a, cls.child_a),
            (cls.family_b, cls.primary_b),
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
            family=cls.family_b,
            guardian=cls.primary_b,
            child=cls.child_b,
            role=GuardianRole.PRIMARY,
            created_by=cls.primary_b,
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

        decide_contact_request(
            guardian=cls.primary_a,
            approval_id=cls.approval_a.pk,
            decision=ContactApprovalDecision.APPROVED,
        )
        decide_contact_request(
            guardian=cls.primary_b,
            approval_id=cls.approval_b.pk,
            decision=ContactApprovalDecision.APPROVED,
        )

        cls.relationship = ContactRelationship.objects.get(
            source_request=cls.contact_request,
        )

    def setUp(self):
        self.client = APIClient()
        self.list_url = reverse("contacts:contact-list")
        self.block_url = reverse(
            "contacts:relationship-block",
            kwargs={
                "relationship_id": self.relationship.pk,
            },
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

    def _block(self, data=None, **kwargs):
        return self.client.post(
            self.block_url,
            {} if data is None else data,
            format="json",
            **kwargs,
        )

    def _add_secondary(self, *, family, child, primary, label):
        """Agrega un tutor SECONDARY activo para un escenario M4.5."""
        secondary = User.objects.create_adult(
            email=f"contacts-api-secondary-{label}@example.com",
            alias=f"cp38.sec.{label.replace('-', '_')}",
            password="SecurePassword123!",
        )

        FamilyMembership.objects.create(
            family=family,
            user=secondary,
        )

        GuardianRelationship.objects.create(
            family=family,
            guardian=secondary,
            child=child,
            role=GuardianRole.SECONDARY,
            created_by=primary,
        )

        return secondary

    def _assert_private(self, response):
        self.assertEqual(
            response["Cache-Control"],
            "no-store, no-cache, max-age=0",
        )
        self.assertEqual(
            response["Pragma"],
            "no-cache",
        )

    def test_contacts_001_both_children_see_active_relationship(self):
        # Contacto ACTIVE y doble tutela M4.5 en ambos menores.
        self._add_secondary(
            family=self.family_a,
            child=self.child_a,
            primary=self.primary_a,
            label="positive-a",
        )

        self._add_secondary(
            family=self.family_b,
            child=self.child_b,
            primary=self.primary_b,
            label="positive-b",
        )

        for child, other in (
            (self.child_a, self.child_b),
            (self.child_b, self.child_a),
        ):
            with self.subTest(child=child.pk):
                self._authenticate(child)

                response = self.client.get(self.list_url)

                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.data["count"], 1)
                self.assertEqual(
                    len(response.data["results"]),
                    1,
                )

                item = response.data["results"][0]

                self.assertEqual(
                    str(item["id"]),
                    str(self.relationship.pk),
                )
                self.assertEqual(
                    item["alias"],
                    other.alias,
                )
                self.assertEqual(
                    item["status"],
                    ContactRelationshipStatus.ACTIVE,
                )
                self.assertTrue(
                    item["communication_enabled"]
                )
                self.assertEqual(
                    set(item),
                    {
                        "id",
                        "alias",
                        "status",
                        "communication_enabled",
                        "created_at",
                    },
                )

                self._assert_private(response)

    def test_contacts_cp38_single_primary_disables_chat(self):
        """Contacto ACTIVE no implica autorización M4.5."""
        from modules.messaging.authorization import (
            current_communication_authorization,
        )

        # A conserva un único PRIMARY; B tiene doble tutela.
        self._add_secondary(
            family=self.family_b,
            child=self.child_b,
            primary=self.primary_b,
            label="cp38-b",
        )

        self.assertEqual(
            self.relationship.status,
            ContactRelationshipStatus.ACTIVE,
        )

        # M3 conserva el permiso de contacto.
        self.assertTrue(
            can_communicate(
                child_a=self.child_a,
                child_b=self.child_b,
            )
        )

        for child, other in (
            (self.child_a, self.child_b),
            (self.child_b, self.child_a),
        ):
            with self.subTest(child=child.pk):
                # Messaging rechaza la comunicación efectiva.
                authorization = current_communication_authorization(
                    child_id=child.pk,
                    counterpart_id=other.pk,
                )
                self.assertIsNone(authorization)

                # Contacts informa el mismo estado a la aplicación.
                self._authenticate(child)
                response = self.client.get(self.list_url)

                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.data["count"], 1)

                item = response.data["results"][0]

                self.assertEqual(
                    str(item["id"]),
                    str(self.relationship.pk),
                )
                self.assertEqual(
                    item["status"],
                    ContactRelationshipStatus.ACTIVE,
                )
                self.assertFalse(item["communication_enabled"])

                self._assert_private(response)

        # CP-38: el endpoint HTTP tampoco debe crear la conversación.
        from modules.messaging.models import Conversation

        self.assertEqual(Conversation.objects.count(), 0)

        self._authenticate(self.child_a)

        with patch("modules.messaging.api.throttling._consume"):
            resolve_response = self.client.post(
                reverse("messaging:conversation-resolve"),
                {"relationship_id": str(self.relationship.pk)},
                format="json",
            )

        # Contrato HTTP: autorización no disponible, sin revelar tutelas.
        self.assertEqual(resolve_response.status_code, 409)
        self.assertEqual(
            resolve_response.data,
            {
                "error": {
                    "code": "communication_unavailable",
                    "detail": "La operación no está disponible actualmente.",
                },
            },
        )

        # Un rechazo no puede materializar una conversación.
        self.assertEqual(Conversation.objects.count(), 0)

    def test_contacts_002_block_default_reason_is_immediate_and_bilateral(self):
        self._authenticate(self.child_a)

        response = self._block()

        self.assertEqual(response.status_code, 201)
        self.assertEqual(
            response.data["relationship_id"],
            str(self.relationship.pk),
        )
        self.assertEqual(
            response.data["blocked_alias"],
            self.child_b.alias,
        )
        self.assertEqual(
            response.data["reason"],
            ContactBlockReason.NOT_SPECIFIED,
        )
        self.assertEqual(
            response.data["status"],
            ContactBlockStatus.ACTIVE,
        )
        self.assertEqual(
            set(response.data),
            {
                "id",
                "relationship_id",
                "blocked_alias",
                "reason",
                "status",
                "created_at",
            },
        )
        self._assert_private(response)

        block = ContactBlock.objects.get(
            pk=response.data["id"],
        )

        self.assertEqual(
            block.blocker_id,
            self.child_a.pk,
        )
        self.assertEqual(
            block.blocked_id,
            self.child_b.pk,
        )

        self.relationship.refresh_from_db()
        self.assertEqual(
            self.relationship.status,
            ContactRelationshipStatus.ACTIVE,
        )

        self.assertFalse(
            can_communicate(
                child_a=self.child_a,
                child_b=self.child_b,
            )
        )
        self.assertFalse(
            can_communicate(
                child_a=self.child_b,
                child_b=self.child_a,
            )
        )

        # La relación sigue visible, pero ya no comunicable.
        for child in (
            self.child_a,
            self.child_b,
        ):
            self._authenticate(child)

            contacts = self.client.get(self.list_url)

            self.assertEqual(contacts.status_code, 200)
            self.assertEqual(contacts.data["count"], 1)
            self.assertFalse(
                contacts.data["results"][0][
                    "communication_enabled"
                ]
            )

    def test_contacts_003_explicit_reason_is_preserved(self):
        self._authenticate(self.child_a)

        response = self._block({
            "reason": ContactBlockReason.UNCOMFORTABLE,
        })

        self.assertEqual(response.status_code, 201)
        self.assertEqual(
            response.data["reason"],
            ContactBlockReason.UNCOMFORTABLE,
        )

        block = ContactBlock.objects.get(
            pk=response.data["id"],
        )
        self.assertEqual(
            block.reason,
            ContactBlockReason.UNCOMFORTABLE,
        )

    def test_contacts_004_duplicate_direction_returns_conflict(self):
        self._authenticate(self.child_a)

        first = self._block()
        second = self._block()

        self.assertEqual(first.status_code, 201)
        self.assertEqual(second.status_code, 409)

        self.assertEqual(
            ContactBlock.objects.filter(
                blocker=self.child_a,
                blocked=self.child_b,
                status=ContactBlockStatus.ACTIVE,
            ).count(),
            1,
        )

    def test_contacts_005_reciprocal_block_is_independent(self):
        self._authenticate(self.child_a)

        first = self._block({
            "reason": ContactBlockReason.UNCOMFORTABLE,
        })
        self.assertEqual(first.status_code, 201)

        self._authenticate(self.child_b)

        reciprocal = self._block({
            "reason": ContactBlockReason.NO_LONGER_WANT_CONTACT,
        })

        self.assertEqual(reciprocal.status_code, 201)

        self.assertEqual(
            ContactBlock.objects.filter(
                pair=self.relationship.pair,
                status=ContactBlockStatus.ACTIVE,
            ).count(),
            2,
        )

    def test_contacts_006_unrelated_child_cannot_block_relationship(self):
        outsider = User.objects.create_child(
            alias="contacts.api.outsider",
        )

        self._authenticate(outsider)

        response = self._block()

        self.assertEqual(response.status_code, 404)
        self.assertFalse(
            ContactBlock.objects.filter(
                blocker=outsider,
            ).exists()
        )

    def test_contacts_007_revoked_relationship_is_not_listed_or_blockable(self):
        revoke_contact_relationship(
            guardian=self.primary_a,
            relationship_id=self.relationship.pk,
        )

        self._authenticate(self.child_a)

        contacts = self.client.get(self.list_url)
        block = self._block()

        self.assertEqual(contacts.status_code, 200)
        self.assertEqual(contacts.data["count"], 0)
        self.assertEqual(block.status_code, 409)

        self.assertFalse(
            ContactBlock.objects.exists()
        )

    def test_contacts_008_invalid_or_extra_reason_is_rejected(self):
        self._authenticate(self.child_a)

        cases = (
            {"reason": "FREE_TEXT_REASON"},
            {
                "reason": ContactBlockReason.UNCOMFORTABLE,
                "comment": "texto libre no permitido",
            },
        )

        for payload in cases:
            with self.subTest(payload=payload):
                response = self._block(payload)

                self.assertEqual(
                    response.status_code,
                    400,
                )

        self.assertFalse(
            ContactBlock.objects.exists()
        )

    def test_contacts_009_authentication_roles_and_inactive_child(self):
        self.client.credentials()

        anonymous_list = self.client.get(
            self.list_url
        )
        anonymous_block = self._block()

        self.assertEqual(
            anonymous_list.status_code,
            401,
        )
        self.assertEqual(
            anonymous_block.status_code,
            401,
        )

        self._authenticate(self.primary_a)

        adult_list = self.client.get(
            self.list_url
        )
        adult_block = self._block()

        self.assertEqual(
            adult_list.status_code,
            403,
        )
        self.assertEqual(
            adult_block.status_code,
            403,
        )

        self._authenticate(self.child_a)

        User.objects.filter(
            pk=self.child_a.pk,
        ).update(
            is_active=False,
        )

        inactive_list = self.client.get(
            self.list_url
        )
        inactive_block = self._block()

        self.assertEqual(
            inactive_list.status_code,
            401,
        )
        self.assertEqual(
            inactive_block.status_code,
            401,
        )

        self.assertFalse(
            ContactBlock.objects.exists()
        )

    def test_contacts_010_throttling_fails_closed(self):
        self._authenticate(self.child_a)

        cases = (
            (
                "get",
                self.list_url,
                "read",
            ),
            (
                "post",
                self.block_url,
                "mutation",
            ),
        )

        for method, url, scope in cases:
            with self.subTest(scope=scope):
                self.consume_quota.reset_mock()
                self.consume_quota.side_effect = (
                    Throttled(wait=3)
                )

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
                    user_id=self.child_a.pk,
                    origin="2001:db8::10",
                )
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

        self.assertFalse(
            ContactBlock.objects.exists()
        )
