import uuid
from unittest.mock import patch

from django.test import TestCase
from django.urls import reverse

from rest_framework.exceptions import Throttled
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import AccessToken

from modules.accounts.models import User
from modules.contacts.models import (
    ContactApproval,
    ContactApprovalDecision,
    ContactRelationship,
)
from modules.contacts.services import (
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
from modules.messaging.api.throttling import (
    MessagingRateLimitUnavailable,
)
from modules.messaging.models import (
    Conversation,
    Message,
)


class MessagingAPITests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.primary_a = User.objects.create_adult(
            email="m4-api-primary-a@example.com",
            alias="m4.api.primary.a",
            password="SecurePassword123!",
        )
        cls.primary_b = User.objects.create_adult(
            email="m4-api-primary-b@example.com",
            alias="m4.api.primary.b",
            password="SecurePassword123!",
        )

        cls.child_a = User.objects.create_child(
            alias="m4.api.child.a",
        )
        cls.child_b = User.objects.create_child(
            alias="m4.api.child.b",
        )

        cls.family_a = Family.objects.create(
            name="M4 API Family A",
            created_by=cls.primary_a,
        )
        cls.family_b = Family.objects.create(
            name="M4 API Family B",
            created_by=cls.primary_b,
        )

        cls.secondary_a = User.objects.create_adult(
            email="m4-api-secondary-a@example.com",
            alias="m4.api.secondary.a",
            password="SecurePassword123!",
        )

        cls.secondary_b = User.objects.create_adult(
            email="m4-api-secondary-b@example.com",
            alias="m4.api.secondary.b",
            password="SecurePassword123!",
        )

        for family, primary, secondary, child in (
            (
                cls.family_a,
                cls.primary_a,
                cls.secondary_a,
                cls.child_a,
            ),
            (
                cls.family_b,
                cls.primary_b,
                cls.secondary_b,
                cls.child_b,
            ),
        ):
            # Membresías originales y nueva membresía secundaria.
            FamilyMembership.objects.create(
                family=family,
                user=primary,
            )

            FamilyMembership.objects.create(
                family=family,
                user=secondary,
            )

            FamilyMembership.objects.create(
                family=family,
                user=child,
            )

            # Tutela principal original.
            GuardianRelationship.objects.create(
                family=family,
                guardian=primary,
                child=child,
                role=GuardianRole.PRIMARY,
                created_by=primary,
            )

            # Segunda tutela incorporada en M4.5.
            GuardianRelationship.objects.create(
                family=family,
                guardian=secondary,
                child=child,
                role=GuardianRole.SECONDARY,
                created_by=primary,
            )


        request = create_contact_request_by_alias(
            requester=cls.child_a,
            alias=cls.child_b.alias,
        )

        approval_a = ContactApproval.objects.get(
            contact_request=request,
            child=cls.child_a,
        )
        approval_b = ContactApproval.objects.get(
            contact_request=request,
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

        cls.relationship = (
            ContactRelationship.objects.get(
                source_request=request,
            )
        )

    def setUp(self):
        self.client = APIClient()

        # Los tests generales de API validan el contrato HTTP,
        # no las propiedades distribuidas del rate limiter.
        # M4-RL posee suites dedicadas con Redis real.
        patcher = patch(
            "modules.messaging.api.throttling._consume"
        )
        self.consume_rate_limit = patcher.start()
        self.addCleanup(patcher.stop)

        self.resolve_url = reverse(
            "messaging:conversation-resolve"
        )
        self.list_url = reverse(
            "messaging:conversation-list"
        )

    def _authenticate(self, user):
        access = AccessToken.for_user(user)

        self.client.credentials(
            HTTP_AUTHORIZATION=f"Bearer {access}"
        )

    def _resolve(self):
        self._authenticate(self.child_a)

        return self.client.post(
            self.resolve_url,
            {
                "relationship_id": str(
                    self.relationship.pk
                ),
            },
            format="json",
        )

    def _messages_url(self, conversation_id):
        return reverse(
            "messaging:conversation-messages",
            kwargs={
                "conversation_id": conversation_id,
            },
        )

    def _detail_url(self, conversation_id):
        return reverse(
            "messaging:conversation-detail",
            kwargs={
                "conversation_id": conversation_id,
            },
        )

    def _send(
        self,
        *,
        conversation_id,
        body="Hola",
        client_message_id=None,
        sender=None,
    ):
        self._authenticate(
            sender or self.child_a
        )

        return self.client.post(
            self._messages_url(
                conversation_id
            ),
            {
                "client_message_id": str(
                    client_message_id
                    or uuid.uuid4()
                ),
                "body": body,
            },
            format="json",
        )

    def _assert_no_cache(self, response):
        self.assertEqual(
            response["Cache-Control"],
            "no-store, no-cache, max-age=0",
        )
        self.assertEqual(
            response["Pragma"],
            "no-cache",
        )

    def _assert_error(
        self,
        response,
        *,
        status_code,
        code,
    ):
        self.assertEqual(
            response.status_code,
            status_code,
        )

        self.assertIn(
            "error",
            response.data,
        )

        self.assertEqual(
            response.data["error"]["code"],
            code,
        )

        self.assertIn(
            "detail",
            response.data["error"],
        )

        self._assert_no_cache(response)

    def test_api_001_unauthenticated_request_is_401(
        self,
    ):
        response = self.client.get(
            self.list_url
        )

        self._assert_error(
            response,
            status_code=401,
            code="authentication_failed",
        )

    def test_api_002_adult_is_forbidden(
        self,
    ):
        self._authenticate(
            self.primary_a
        )

        response = self.client.get(
            self.list_url
        )

        self._assert_error(
            response,
            status_code=403,
            code="role_not_allowed",
        )

    def test_api_003_resolve_new_conversation_returns_201(
        self,
    ):
        response = self._resolve()

        self.assertEqual(
            response.status_code,
            201,
        )

        self._assert_no_cache(response)

        self.assertEqual(
            response.data["counterpart_alias"],
            self.child_b.alias,
        )
        self.assertTrue(
            response.data[
                "communication_enabled"
            ]
        )
        self.assertIsNone(
            response.data[
                "last_message_at"
            ]
        )

        self.assertEqual(
            Conversation.objects.count(),
            1,
        )

        self.assertEqual(
            set(response.data),
            {
                "id",
                "counterpart_alias",
                "communication_enabled",
                "created_at",
                "last_message_at",
            },
        )

    def test_api_004_resolve_existing_conversation_returns_200(
        self,
    ):
        first = self._resolve()
        second = self._resolve()

        self.assertEqual(
            first.status_code,
            201,
        )
        self.assertEqual(
            second.status_code,
            200,
        )

        self.assertEqual(
            first.data["id"],
            second.data["id"],
        )

        self.assertEqual(
            Conversation.objects.count(),
            1,
        )

    def test_api_005_historical_resolve_after_revoke_returns_200(
        self,
    ):
        first = self._resolve()

        revoke_contact_relationship(
            guardian=self.primary_a,
            relationship_id=self.relationship.pk,
        )

        second = self._resolve()

        self.assertEqual(
            second.status_code,
            200,
        )

        self.assertEqual(
            second.data["id"],
            first.data["id"],
        )

        self.assertFalse(
            second.data[
                "communication_enabled"
            ]
        )

    def test_api_006_unknown_relationship_returns_404(
        self,
    ):
        self._authenticate(
            self.child_a
        )

        response = self.client.post(
            self.resolve_url,
            {
                "relationship_id": str(
                    uuid.uuid4()
                ),
            },
            format="json",
        )

        self._assert_error(
            response,
            status_code=404,
            code="resource_not_found",
        )

    def test_api_007_resolve_rejects_unknown_fields(
        self,
    ):
        self._authenticate(
            self.child_a
        )

        response = self.client.post(
            self.resolve_url,
            {
                "relationship_id": str(
                    self.relationship.pk
                ),
                "child_id": str(
                    self.child_b.pk
                ),
            },
            format="json",
        )

        self._assert_error(
            response,
            status_code=400,
            code="invalid_request",
        )

        self.assertIn(
            "fields",
            response.data["error"],
        )

        self.assertEqual(
            Conversation.objects.count(),
            0,
        )

    def test_api_008_send_new_message_returns_201(
        self,
    ):
        resolved = self._resolve()
        conversation_id = resolved.data["id"]
        client_id = uuid.uuid4()

        response = self._send(
            conversation_id=conversation_id,
            body="Hola desde la API 👋",
            client_message_id=client_id,
        )

        self.assertEqual(
            response.status_code,
            201,
        )
        self._assert_no_cache(response)

        self.assertEqual(
            response.data["conversation_id"],
            conversation_id,
        )
        self.assertEqual(
            response.data["sequence"],
            1,
        )
        self.assertEqual(
            response.data["body"],
            "Hola desde la API 👋",
        )
        self.assertTrue(
            response.data["sent_by_me"]
        )
        self.assertEqual(
            response.data[
                "client_message_id"
            ],
            str(client_id),
        )
        self.assertIsNotNone(
            response.data["cursor"]
        )

        self.assertEqual(
            set(response.data),
            {
                "id",
                "conversation_id",
                "sequence",
                "body",
                "sent_by_me",
                "client_message_id",
                "created_at",
                "cursor",
            },
        )

        self.assertEqual(
            Message.objects.count(),
            1,
        )

    def test_api_009_identical_retry_returns_200_and_same_message(
        self,
    ):
        resolved = self._resolve()
        conversation_id = resolved.data["id"]
        client_id = uuid.uuid4()

        first = self._send(
            conversation_id=conversation_id,
            body="Mensaje idempotente",
            client_message_id=client_id,
        )
        second = self._send(
            conversation_id=conversation_id,
            body="Mensaje idempotente",
            client_message_id=client_id,
        )

        self.assertEqual(
            first.status_code,
            201,
        )
        self.assertEqual(
            second.status_code,
            200,
        )

        self.assertEqual(
            first.data["id"],
            second.data["id"],
        )
        self.assertEqual(
            first.data["sequence"],
            second.data["sequence"],
        )

        self.assertEqual(
            Message.objects.count(),
            1,
        )

    def test_api_010_idempotency_conflict_returns_409(
        self,
    ):
        resolved = self._resolve()
        conversation_id = resolved.data["id"]
        client_id = uuid.uuid4()

        first = self._send(
            conversation_id=conversation_id,
            body="Contenido original",
            client_message_id=client_id,
        )

        self.assertEqual(
            first.status_code,
            201,
        )

        second = self._send(
            conversation_id=conversation_id,
            body="Contenido diferente",
            client_message_id=client_id,
        )

        self._assert_error(
            second,
            status_code=409,
            code="idempotency_conflict",
        )

        self.assertEqual(
            Message.objects.count(),
            1,
        )

    def test_api_011_new_send_after_revoke_returns_409(
        self,
    ):
        resolved = self._resolve()
        conversation_id = resolved.data["id"]

        revoke_contact_relationship(
            guardian=self.primary_a,
            relationship_id=self.relationship.pk,
        )

        response = self._send(
            conversation_id=conversation_id,
            body="No debe enviarse",
        )

        self._assert_error(
            response,
            status_code=409,
            code="communication_unavailable",
        )

        self.assertEqual(
            Message.objects.count(),
            0,
        )

    def test_api_012_history_is_visible_after_revoke(
        self,
    ):
        resolved = self._resolve()
        conversation_id = resolved.data["id"]

        sent = self._send(
            conversation_id=conversation_id,
            body="Mensaje histórico",
        )

        self.assertEqual(
            sent.status_code,
            201,
        )

        revoke_contact_relationship(
            guardian=self.primary_a,
            relationship_id=self.relationship.pk,
        )

        self._authenticate(
            self.child_a
        )

        response = self.client.get(
            self._messages_url(
                conversation_id
            )
        )

        self.assertEqual(
            response.status_code,
            200,
        )

        self.assertEqual(
            len(response.data["results"]),
            1,
        )
        self.assertEqual(
            response.data[
                "results"
            ][0]["body"],
            "Mensaje histórico",
        )

    def test_api_013_recipient_does_not_receive_client_message_id(
        self,
    ):
        resolved = self._resolve()
        conversation_id = resolved.data["id"]

        sent = self._send(
            conversation_id=conversation_id,
            body="Privacidad",
        )

        self.assertEqual(
            sent.status_code,
            201,
        )

        self._authenticate(
            self.child_b
        )

        response = self.client.get(
            self._messages_url(
                conversation_id
            )
        )

        self.assertEqual(
            response.status_code,
            200,
        )

        message = response.data[
            "results"
        ][0]

        self.assertFalse(
            message["sent_by_me"]
        )
        self.assertIsNone(
            message["client_message_id"]
        )

    def test_api_014_foreign_conversation_returns_404(
        self,
    ):
        resolved = self._resolve()
        conversation_id = resolved.data["id"]

        outsider = User.objects.create_child(
            alias=(
                "m4.api.out."
                f"{uuid.uuid4().hex[:8]}"
            ),
        )

        self._authenticate(
            outsider
        )

        detail = self.client.get(
            self._detail_url(
                conversation_id
            )
        )

        history = self.client.get(
            self._messages_url(
                conversation_id
            ),
            {
                "before": "invalid-cursor",
            },
        )

        self._assert_error(
            detail,
            status_code=404,
            code="resource_not_found",
        )
        self._assert_error(
            history,
            status_code=404,
            code="resource_not_found",
        )

    def test_api_015_before_and_after_together_return_400(
        self,
    ):
        resolved = self._resolve()
        conversation_id = resolved.data["id"]

        response = self.client.get(
            self._messages_url(
                conversation_id
            ),
            {
                "before": "x",
                "after": "y",
            },
        )

        self._assert_error(
            response,
            status_code=400,
            code="invalid_request",
        )

    def test_api_016_invalid_cursor_returns_400(
        self,
    ):
        resolved = self._resolve()
        conversation_id = resolved.data["id"]

        response = self.client.get(
            self._messages_url(
                conversation_id
            ),
            {
                "before": (
                    "cursor-firmado-invalido"
                ),
            },
        )

        self._assert_error(
            response,
            status_code=400,
            code="invalid_request",
        )

    def test_api_017_invalid_limit_returns_400(
        self,
    ):
        resolved = self._resolve()
        conversation_id = resolved.data["id"]

        for limit in (
            "0",
            "101",
            "invalid",
        ):
            with self.subTest(limit=limit):
                response = self.client.get(
                    self._messages_url(
                        conversation_id
                    ),
                    {
                        "limit": limit,
                    },
                )

                self._assert_error(
                    response,
                    status_code=400,
                    code="invalid_request",
                )

    def test_api_018_send_rejects_unknown_fields(
        self,
    ):
        resolved = self._resolve()
        conversation_id = resolved.data["id"]

        self._authenticate(
            self.child_a
        )

        response = self.client.post(
            self._messages_url(
                conversation_id
            ),
            {
                "client_message_id": str(
                    uuid.uuid4()
                ),
                "body": "Hola",
                "sender": str(
                    self.child_a.pk
                ),
            },
            format="json",
        )

        self._assert_error(
            response,
            status_code=400,
            code="invalid_request",
        )

        self.assertEqual(
            Message.objects.count(),
            0,
        )

    def test_api_019_whitespace_only_body_returns_400(
        self,
    ):
        resolved = self._resolve()
        conversation_id = resolved.data["id"]

        response = self._send(
            conversation_id=conversation_id,
            body="  \n\t  ",
        )

        self._assert_error(
            response,
            status_code=400,
            code="invalid_request",
        )

        self.assertIn(
            "fields",
            response.data["error"],
        )

        self.assertEqual(
            Message.objects.count(),
            0,
        )

    def test_api_020_conversation_list_has_no_count(
        self,
    ):
        resolved = self._resolve()

        self._authenticate(
            self.child_a
        )

        response = self.client.get(
            self.list_url
        )

        self.assertEqual(
            response.status_code,
            200,
        )

        self._assert_no_cache(response)

        self.assertEqual(
            set(response.data),
            {
                "results",
                "next_cursor",
                "has_more",
            },
        )

        self.assertNotIn(
            "count",
            response.data,
        )

        self.assertEqual(
            len(response.data["results"]),
            1,
        )

        self.assertEqual(
            response.data[
                "results"
            ][0]["id"],
            resolved.data["id"],
        )

    def test_api_021_message_response_exposes_no_crypto_metadata(
        self,
    ):
        resolved = self._resolve()
        conversation_id = resolved.data["id"]

        response = self._send(
            conversation_id=conversation_id,
            body="Privacidad criptográfica",
        )

        self.assertEqual(
            response.status_code,
            201,
        )

        forbidden = {
            "sender",
            "sender_id",
            "authorization_relationship",
            "authorization_relationship_id",
            "conversation_key",
            "conversation_key_id",
            "ciphertext",
            "nonce",
            "kek_version",
            "wrapped_dek",
            "wrap_nonce",
        }

        self.assertTrue(
            forbidden.isdisjoint(
                response.data.keys()
            )
        )

    def test_api_022_invalid_inbox_cursor_returns_400(
        self,
    ):
        self._authenticate(
            self.child_a
        )

        response = self.client.get(
            self.list_url,
            {
                "cursor": "cursor-invalido",
            },
        )

        self._assert_error(
            response,
            status_code=400,
            code="invalid_request",
        )

    def test_api_023_conversation_list_rejects_unknown_query_fields(
        self,
    ):
        self._authenticate(
            self.child_a
        )

        response = self.client.get(
            self.list_url,
            {
                "page": "2",
            },
        )

        self._assert_error(
            response,
            status_code=400,
            code="invalid_request",
        )
    def test_api_024_resolve_consumes_operation_and_global(
        self,
    ):
        response = self._resolve()

        self.assertEqual(
            response.status_code,
            201,
        )

        quota_sets = (
            self.consume_rate_limit
            .call_args.kwargs["quota_sets"]
        )

        self.assertEqual(
            [item[0] for item in quota_sets],
            [
                "conversation_resolve",
                "global",
            ],
        )

    def test_api_025_read_consumes_operation_and_global(
        self,
    ):
        self._authenticate(
            self.child_a
        )

        response = self.client.get(
            self.list_url
        )

        self.assertEqual(
            response.status_code,
            200,
        )

        quota_sets = (
            self.consume_rate_limit
            .call_args.kwargs["quota_sets"]
        )

        self.assertEqual(
            [item[0] for item in quota_sets],
            ["read", "global"],
        )

    def test_api_026_new_send_consumes_global_then_create(
        self,
    ):
        resolved = self._resolve()
        self.consume_rate_limit.reset_mock()

        response = self._send(
            conversation_id=resolved.data["id"],
            body="Mensaje nuevo",
        )

        self.assertEqual(
            response.status_code,
            201,
        )

        calls = (
            self.consume_rate_limit
            .call_args_list
        )

        self.assertEqual(
            len(calls),
            2,
        )

        scopes = [
            [
                item[0]
                for item in call.kwargs[
                    "quota_sets"
                ]
            ]
            for call in calls
        ]

        self.assertEqual(
            scopes,
            [
                ["global"],
                ["message_create"],
            ],
        )

    def test_api_027_replay_consumes_global_only(
        self,
    ):
        resolved = self._resolve()
        conversation_id = resolved.data["id"]
        client_id = uuid.uuid4()

        first = self._send(
            conversation_id=conversation_id,
            body="Replay",
            client_message_id=client_id,
        )

        self.assertEqual(
            first.status_code,
            201,
        )

        self.consume_rate_limit.reset_mock()

        replay = self._send(
            conversation_id=conversation_id,
            body="Replay",
            client_message_id=client_id,
        )

        self.assertEqual(
            replay.status_code,
            200,
        )

        calls = (
            self.consume_rate_limit
            .call_args_list
        )

        self.assertEqual(
            len(calls),
            1,
        )

        self.assertEqual(
            [
                item[0]
                for item in calls[
                    0
                ].kwargs["quota_sets"]
            ],
            ["global"],
        )

    def test_api_028_idempotency_conflict_consumes_global_only(
        self,
    ):
        resolved = self._resolve()
        conversation_id = resolved.data["id"]
        client_id = uuid.uuid4()

        created = self._send(
            conversation_id=conversation_id,
            body="Original",
            client_message_id=client_id,
        )

        self.assertEqual(
            created.status_code,
            201,
        )

        self.consume_rate_limit.reset_mock()

        conflict = self._send(
            conversation_id=conversation_id,
            body="Distinto",
            client_message_id=client_id,
        )

        self.assertEqual(
            conflict.status_code,
            409,
        )

        calls = (
            self.consume_rate_limit
            .call_args_list
        )

        self.assertEqual(
            len(calls),
            1,
        )

        self.assertEqual(
            [
                item[0]
                for item in calls[
                    0
                ].kwargs["quota_sets"]
            ],
            ["global"],
        )

    def test_api_029_create_quota_429_does_not_persist_message(
        self,
    ):
        resolved = self._resolve()
        conversation_id = resolved.data["id"]

        self.consume_rate_limit.reset_mock()

        self.consume_rate_limit.side_effect = [
            None,
            Throttled(wait=7),
        ]

        response = self._send(
            conversation_id=conversation_id,
            body="Debe limitarse",
        )

        self._assert_error(
            response,
            status_code=429,
            code="rate_limited",
        )

        self.assertEqual(
            response["Retry-After"],
            "7",
        )

        self.assertEqual(
            Message.objects.count(),
            0,
        )

        conversation = (
            Conversation.objects.get(
                pk=conversation_id
            )
        )

        self.assertEqual(
            conversation.next_message_sequence,
            1,
        )

    def test_api_030_redis_failure_returns_safe_503(
        self,
    ):
        self._authenticate(
            self.child_a
        )

        self.consume_rate_limit.side_effect = (
            MessagingRateLimitUnavailable()
        )

        response = self.client.get(
            self.list_url
        )

        self._assert_error(
            response,
            status_code=503,
            code="service_unavailable",
        )
