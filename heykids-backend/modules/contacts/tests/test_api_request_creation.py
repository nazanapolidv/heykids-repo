from datetime import timedelta
from unittest.mock import patch
from uuid import UUID

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from rest_framework.exceptions import Throttled
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import AccessToken

from modules.families.models import FamilyStatus
from modules.accounts.models import User
from modules.contacts.api.throttling import ContactRateLimitUnavailable
from modules.contacts.models import (
    ContactApproval,
    ContactApprovalDecision,
    ContactBlockReason,
    ContactDiscoveryToken,
    ContactRelationship,
    ContactRelationshipStatus,
    ContactRequest,
    ContactRequestStatus,
    DiscoveryTokenStatus,
)
from modules.contacts.services import (
    block_contact,
    generate_discovery_token,
    revoke_contact_relationship,
)
from modules.contacts.tests.test_services import BlockContactTests


class ContactRequestCreationAPITests(TestCase):
    @classmethod
    def setUpTestData(cls):
        BlockContactTests.setUpTestData.__func__(cls)

    def setUp(self):
        self.client = APIClient()
        self.alias_url = reverse("contacts:request-by-alias")
        self.qr_url = reverse("contacts:request-by-qr")

        patcher = patch(
            "modules.contacts.api.throttling.consume_contact_quota"
        )
        self.consume_quota = patcher.start()
        self.addCleanup(patcher.stop)

    def _authenticate(self, user):
        access = AccessToken.for_user(user)
        self.client.credentials(
            HTTP_AUTHORIZATION=f"Bearer {access}"
        )

    def _post(self, url, data, **kwargs):
        return self.client.post(
            url,
            data,
            format="json",
            **kwargs,
        )

    def _allow_new_request(self):
        # El fixture tiene una relación aprobada. La revocamos
        # mediante el service, conservando su historial.
        revoke_contact_relationship(
            guardian=self.primary_a,
            relationship_id=self.relationship.pk,
        )

    def _assert_private(self, response):
        self.assertEqual(
            response["Cache-Control"],
            "no-store, no-cache, max-age=0",
        )
        self.assertEqual(response["Pragma"], "no-cache")

    def _assert_pending_request(self, response):
        self.assertEqual(response.status_code, 201)
        self.assertEqual(
            set(response.data),
            {"id", "target_alias", "status", "created_at"},
        )
        self.assertEqual(
            response.data["target_alias"],
            self.child_b.alias,
        )
        self.assertEqual(
            response.data["status"],
            ContactRequestStatus.PENDING,
        )
        self._assert_private(response)

        contact_request = ContactRequest.objects.get(
            pk=UUID(str(response.data["id"])),
        )

        self.assertEqual(
            contact_request.requester_id,
            self.child_a.pk,
        )
        self.assertEqual(
            contact_request.target_id,
            self.child_b.pk,
        )
        self.assertIsNone(contact_request.resolved_by_id)
        self.assertIsNone(contact_request.resolved_at)

        approvals = list(
            ContactApproval.objects.filter(
                contact_request=contact_request,
            )
        )
        self.assertEqual(len(approvals), 2)
        self.assertEqual(
            {approval.child_id for approval in approvals},
            {self.child_a.pk, self.child_b.pk},
        )

        for approval in approvals:
            self.assertEqual(
                approval.decision,
                ContactApprovalDecision.PENDING,
            )
            self.assertIsNone(approval.decided_by_id)
            self.assertIsNone(approval.decided_at)

        self.assertFalse(
            ContactRelationship.objects.filter(
                pair=contact_request.pair,
                status=ContactRelationshipStatus.ACTIVE,
            ).exists()
        )

        return contact_request

    def test_create_001_alias_creates_pending_request_only(self):
        self._allow_new_request()
        self._authenticate(self.child_a)

        response = self._post(
            self.alias_url,
            {"alias": f"  {self.child_b.alias.upper()}  "},
        )

        contact_request = self._assert_pending_request(response)
        self.assertEqual(
            contact_request.discovery_method,
            "ALIAS",
        )
        self.assertIsNone(contact_request.discovery_token_id)

    def test_create_002_qr_consumes_token_only_after_success(self):
        self._allow_new_request()
        self._authenticate(self.child_a)

        token, raw_token = generate_discovery_token(
            child=self.child_b,
        )

        response = self._post(
            self.qr_url,
            {"raw_token": raw_token},
        )

        contact_request = self._assert_pending_request(response)
        self.assertEqual(
            contact_request.discovery_method,
            "QR",
        )
        self.assertEqual(
            contact_request.discovery_token_id,
            token.pk,
        )

        token.refresh_from_db()
        self.assertEqual(token.status, DiscoveryTokenStatus.USED)
        self.assertEqual(token.used_by_id, self.child_a.pk)
        self.assertIsNotNone(token.used_at)

        replay = self._post(
            self.qr_url,
            {"raw_token": raw_token},
        )
        invalid = self._post(
            self.qr_url,
            {"raw_token": "token-inexistente"},
        )

        self.assertEqual(replay.status_code, 400)
        self.assertEqual(replay.data, invalid.data)
        self.assertEqual(
            ContactRequest.objects.filter(
                pair=contact_request.pair,
                status=ContactRequestStatus.PENDING,
            ).count(),
            1,
        )

    def test_create_003_duplicate_and_reverse_requests_are_neutral(self):
        self._allow_new_request()
        self._authenticate(self.child_a)

        first = self._post(
            self.alias_url,
            {"alias": self.child_b.alias},
        )
        self.assertEqual(first.status_code, 201)

        duplicate = self._post(
            self.alias_url,
            {"alias": self.child_b.alias},
        )

        self._authenticate(self.child_b)
        reverse = self._post(
            self.alias_url,
            {"alias": self.child_a.alias},
        )
        unavailable = self._post(
            self.alias_url,
            {"alias": "alias.inexistente"},
        )

        for response in (duplicate, reverse):
            self.assertEqual(response.status_code, 404)
            self.assertEqual(response.data, unavailable.data)
            self._assert_private(response)

        self.assertEqual(
            ContactRequest.objects.filter(
                pair=self.relationship.pair,
                status=ContactRequestStatus.PENDING,
            ).count(),
            1,
        )

        # Un QR nuevo no debe consumirse si ya existe una
        # solicitud pendiente para el mismo par.
        self._authenticate(self.child_a)
        token, raw_token = generate_discovery_token(
            child=self.child_b,
        )

        conflict = self._post(
            self.qr_url,
            {"raw_token": raw_token},
        )
        invalid_qr = self._post(
            self.qr_url,
            {"raw_token": "token-inexistente"},
        )

        self.assertEqual(conflict.status_code, 400)
        self.assertEqual(conflict.data, invalid_qr.data)

        token.refresh_from_db()
        self.assertEqual(
            token.status,
            DiscoveryTokenStatus.ISSUED,
        )
        self.assertIsNone(token.used_by_id)
        self.assertIsNone(token.used_at)

    def test_create_004_active_relationship_prevents_new_request(self):
        self._authenticate(self.child_a)

        initial_count = ContactRequest.objects.count()

        response = self._post(
            self.alias_url,
            {"alias": self.child_b.alias},
        )

        self.assertEqual(response.status_code, 404)
        self.assertEqual(
            ContactRequest.objects.count(),
            initial_count,
        )
        self.assertTrue(
            ContactRelationship.objects.filter(
                pk=self.relationship.pk,
                status=ContactRelationshipStatus.ACTIVE,
            ).exists()
        )

    def test_create_005_block_prevents_both_directions(self):
        _, raw_a = generate_discovery_token(child=self.child_a)
        _, raw_b = generate_discovery_token(child=self.child_b)

        block_contact(
            blocker=self.child_a,
            relationship_id=self.relationship.pk,
            reason=ContactBlockReason.UNCOMFORTABLE,
        )

        revoke_contact_relationship(
            guardian=self.primary_a,
            relationship_id=self.relationship.pk,
        )

        initial_count = ContactRequest.objects.count()

        for requester, target, raw_token in (
            (self.child_a, self.child_b, raw_b),
            (self.child_b, self.child_a, raw_a),
        ):
            with self.subTest(requester=requester.pk):
                self._authenticate(requester)

                alias_response = self._post(
                    self.alias_url,
                    {"alias": target.alias},
                )
                qr_response = self._post(
                    self.qr_url,
                    {"raw_token": raw_token},
                )

                self.assertEqual(alias_response.status_code, 404)
                self.assertEqual(qr_response.status_code, 400)
                self._assert_private(alias_response)
                self._assert_private(qr_response)

        self.assertEqual(
            ContactRequest.objects.count(),
            initial_count,
        )
        self.assertEqual(
            ContactDiscoveryToken.objects.filter(
                status=DiscoveryTokenStatus.ISSUED,
            ).count(),
            2,
        )

    def test_create_006_authentication_and_roles(self):
        self._allow_new_request()
        _, raw_token = generate_discovery_token(
            child=self.child_b,
        )

        for url, data in (
            (self.alias_url, {"alias": self.child_b.alias}),
            (self.qr_url, {"raw_token": raw_token}),
        ):
            with self.subTest(url=url):
                self.client.credentials()
                anonymous = self._post(url, data)
                self.assertEqual(anonymous.status_code, 401)

                self._authenticate(self.primary_a)
                adult = self._post(url, data)
                self.assertEqual(adult.status_code, 403)

                self._assert_private(anonymous)
                self._assert_private(adult)

        self._authenticate(self.child_a)
        User.objects.filter(pk=self.child_a.pk).update(
            is_active=False,
        )

        inactive = self._post(
            self.alias_url,
            {"alias": self.child_b.alias},
        )
        self.assertEqual(inactive.status_code, 401)

        self.assertFalse(
            ContactRequest.objects.filter(
                pair=self.relationship.pair,
                status=ContactRequestStatus.PENDING,
            ).exists()
        )

    def test_create_007_rejects_unexpected_payload(self):
        self._allow_new_request()
        self._authenticate(self.child_a)

        cases = (
            (
                self.alias_url,
                {
                    "alias": self.child_b.alias,
                    "requester_id": str(self.child_b.pk),
                },
                "create_contact_request_by_alias",
            ),
            (
                self.qr_url,
                {
                    "raw_token": "abc",
                    "status": "APPROVED",
                },
                "create_contact_request_by_token",
            ),
        )

        for url, data, service_name in cases:
            with self.subTest(url=url):
                with patch(
                    f"modules.contacts.api.views.{service_name}"
                ) as service:
                    response = self._post(url, data)

                self.assertEqual(response.status_code, 400)
                self.assertIn("non_field_errors", response.data)
                service.assert_not_called()

    def test_create_008_throttling_fails_closed(self):
        self._allow_new_request()
        self._authenticate(self.child_a)

        cases = (
            (self.alias_url, "request_alias"),
            (self.qr_url, "request_qr"),
        )

        for url, scope in cases:
            with self.subTest(scope=scope):
                self.consume_quota.reset_mock()
                self.consume_quota.side_effect = Throttled(wait=3)

                with patch(
                    "modules.contacts.api.views."
                    "create_contact_request_by_alias"
                ) as alias_service, patch(
                    "modules.contacts.api.views."
                    "create_contact_request_by_token"
                ) as qr_service:
                    response = self._post(
                        url,
                        {"alias": self.child_b.alias}
                        if scope == "request_alias"
                        else {"raw_token": "abc"},
                        REMOTE_ADDR="2001:db8::10",
                        HTTP_X_FORWARDED_FOR="203.0.113.7",
                    )

                self.assertEqual(response.status_code, 429)
                self.consume_quota.assert_called_once_with(
                    scope=scope,
                    user_id=self.child_a.pk,
                    origin="2001:db8::10",
                )
                alias_service.assert_not_called()
                qr_service.assert_not_called()
                self._assert_private(response)

                self.consume_quota.side_effect = (
                    ContactRateLimitUnavailable()
                )

                unavailable = self._post(
                    url,
                    {"alias": self.child_b.alias}
                    if scope == "request_alias"
                    else {"raw_token": "abc"},
                )

                self.assertEqual(unavailable.status_code, 503)
                self._assert_private(unavailable)

    def test_create_009_qr_failure_rolls_back_request_and_token(self):
        self._allow_new_request()
        self._authenticate(self.child_a)

        token, raw_token = generate_discovery_token(
            child=self.child_b,
        )

        initial_requests = ContactRequest.objects.count()
        initial_approvals = ContactApproval.objects.count()

        # Fuerza un fallo durante la creación de las aprobaciones,
        # después de iniciar la transacción de la solicitud.
        with patch(
            "modules.contacts.services.ContactApproval.save",
            side_effect=RuntimeError("fallo de prueba"),
        ):
            with self.assertRaisesRegex(
                RuntimeError,
                "fallo de prueba",
            ):
                self._post(
                    self.qr_url,
                    {"raw_token": raw_token},
                )

        self.assertEqual(
            ContactRequest.objects.count(),
            initial_requests,
        )
        self.assertEqual(
            ContactApproval.objects.count(),
            initial_approvals,
        )

        token.refresh_from_db()
        self.assertEqual(
            token.status,
            DiscoveryTokenStatus.ISSUED,
        )
        self.assertIsNone(token.used_by_id)
        self.assertIsNone(token.used_at)

        # El mismo QR sigue siendo utilizable después del rollback.
        response = self._post(
            self.qr_url,
            {"raw_token": raw_token},
        )
        self._assert_pending_request(response)

    def test_create_010_inactive_target_is_neutral(self):
        self._authenticate(self.child_a)

        token, raw_token = generate_discovery_token(
            child=self.child_b,
        )

        unavailable_alias = self._post(
            self.alias_url,
            {"alias": "alias.inexistente"},
        )
        invalid_qr = self._post(
            self.qr_url,
            {"raw_token": "token-inexistente"},
        )

        initial_requests = ContactRequest.objects.count()

        User.objects.filter(pk=self.child_b.pk).update(
            is_active=False,
        )

        alias_response = self._post(
            self.alias_url,
            {"alias": self.child_b.alias},
        )
        qr_response = self._post(
            self.qr_url,
            {"raw_token": raw_token},
        )

        self.assertEqual(alias_response.status_code, 404)
        self.assertEqual(qr_response.status_code, 400)
        self.assertEqual(
            alias_response.data,
            unavailable_alias.data,
        )
        self.assertEqual(qr_response.data, invalid_qr.data)
        self.assertEqual(
            ContactRequest.objects.count(),
            initial_requests,
        )

        token.refresh_from_db()
        self.assertEqual(
            token.status,
            DiscoveryTokenStatus.ISSUED,
        )
        self.assertIsNone(token.used_by_id)
        self.assertIsNone(token.used_at)

    def test_create_011_self_and_expired_qr_are_neutral(self):
        self._authenticate(self.child_a)

        token, raw_token = generate_discovery_token(
            child=self.child_a,
        )

        initial_requests = ContactRequest.objects.count()

        invalid_alias = self._post(
            self.alias_url,
            {"alias": "alias.inexistente"},
        )
        invalid_qr = self._post(
            self.qr_url,
            {"raw_token": "token-inexistente"},
        )

        own_alias = self._post(
            self.alias_url,
            {"alias": self.child_a.alias},
        )
        own_qr = self._post(
            self.qr_url,
            {"raw_token": raw_token},
        )

        self.assertEqual(own_alias.status_code, 404)
        self.assertEqual(own_qr.status_code, 400)
        self.assertEqual(own_alias.data, invalid_alias.data)
        self.assertEqual(own_qr.data, invalid_qr.data)

        ContactDiscoveryToken.objects.filter(
            pk=token.pk,
        ).update(
            expires_at=timezone.now() - timedelta(seconds=1),
        )

        expired = self._post(
            self.qr_url,
            {"raw_token": raw_token},
        )

        self.assertEqual(expired.status_code, 400)
        self.assertEqual(expired.data, invalid_qr.data)
        self.assertEqual(
            ContactRequest.objects.count(),
            initial_requests,
        )

        token.refresh_from_db()
        self.assertEqual(
            token.status,
            DiscoveryTokenStatus.ISSUED,
        )
        self.assertIsNone(token.used_by_id)

    def test_create_012_requester_requires_active_family(self):
        self._authenticate(self.child_a)

        _, raw_token = generate_discovery_token(
            child=self.child_b,
        )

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

        initial_requests = ContactRequest.objects.count()

        for url, data in (
            (
                self.alias_url,
                {"alias": self.child_b.alias},
            ),
            (
                self.qr_url,
                {"raw_token": raw_token},
            ),
        ):
            with self.subTest(url=url):
                response = self._post(url, data)
                self.assertEqual(response.status_code, 403)
                self._assert_private(response)

        self.assertEqual(
            ContactRequest.objects.count(),
            initial_requests,
        )

    def test_create_013_target_requires_active_family(self):
        self._authenticate(self.child_a)

        token, raw_token = generate_discovery_token(
            child=self.child_b,
        )

        unavailable_alias = self._post(
            self.alias_url,
            {"alias": "alias.inexistente"},
        )
        invalid_qr = self._post(
            self.qr_url,
            {"raw_token": "token-inexistente"},
        )

        self.family_b.status = FamilyStatus.ARCHIVED
        self.family_b.archived_by = self.primary_b
        self.family_b.archived_at = timezone.now()
        self.family_b.save(
            update_fields=[
                "status",
                "archived_by",
                "archived_at",
                "updated_at",
            ]
        )

        initial_requests = ContactRequest.objects.count()

        alias_response = self._post(
            self.alias_url,
            {"alias": self.child_b.alias},
        )
        qr_response = self._post(
            self.qr_url,
            {"raw_token": raw_token},
        )

        self.assertEqual(alias_response.status_code, 404)
        self.assertEqual(qr_response.status_code, 400)
        self.assertEqual(
            alias_response.data,
            unavailable_alias.data,
        )
        self.assertEqual(qr_response.data, invalid_qr.data)
        self.assertEqual(
            ContactRequest.objects.count(),
            initial_requests,
        )

        token.refresh_from_db()
        self.assertEqual(
            token.status,
            DiscoveryTokenStatus.ISSUED,
        )
        self.assertIsNone(token.used_by_id)