import uuid
from unittest.mock import Mock, patch

from django.db import transaction
from django.test import TestCase
from django.urls import reverse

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
from modules.messaging.crypto import (
    EnvKeyProvider,
    encrypt_message,
    unwrap_dek,
)
from modules.messaging.exceptions import (
    IdempotencyConflictError,
    MessageBlockedError,
)
from modules.messaging.models import (
    ConversationKey,
    Message,
)
from modules.messaging.services import (
    _get_or_create_active_key,
    resolve_conversation,
    send_message,
)
from modules.moderation.enums import (
    DeliveryDecision,
    PolicyScope,
    ProtectionLevel,
)
from modules.moderation.exceptions import (
    ModerationConfigurationError,
    ModerationStateError,
)
from modules.moderation.models import (
    ModerationDecision,
    ModerationSignal,
)
from modules.risk.exceptions import RiskStateError


class ChildChildModerationFixtureMixin:
    fixture_prefix = "m5.cc"

    @classmethod
    def setUpTestData(cls):
        prefix = cls.fixture_prefix

        cls.primary_a = User.objects.create_adult(
            email=f"{prefix}.primary.a@example.com",
            alias=f"{prefix}.primary.a",
            password="SecurePassword123!",
        )
        cls.secondary_a = User.objects.create_adult(
            email=f"{prefix}.secondary.a@example.com",
            alias=f"{prefix}.secondary.a",
            password="SecurePassword123!",
        )
        cls.primary_b = User.objects.create_adult(
            email=f"{prefix}.primary.b@example.com",
            alias=f"{prefix}.primary.b",
            password="SecurePassword123!",
        )
        cls.secondary_b = User.objects.create_adult(
            email=f"{prefix}.secondary.b@example.com",
            alias=f"{prefix}.secondary.b",
            password="SecurePassword123!",
        )

        cls.child_a = User.objects.create_child(
            alias=f"{prefix}.child.a",
        )
        cls.child_b = User.objects.create_child(
            alias=f"{prefix}.child.b",
        )

        cls.family_a = Family.objects.create(
            name=f"{prefix} family A",
            created_by=cls.primary_a,
        )
        cls.family_b = Family.objects.create(
            name=f"{prefix} family B",
            created_by=cls.primary_b,
        )

        for (
            family,
            primary,
            secondary,
            child,
        ) in (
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

            GuardianRelationship.objects.create(
                family=family,
                guardian=primary,
                child=child,
                role=GuardianRole.PRIMARY,
                created_by=primary,
            )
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

        cls.relationship = ContactRelationship.objects.get(
            source_request=request,
        )

        cls.conversation = resolve_conversation(
            child=cls.child_a,
            relationship_id=cls.relationship.pk,
        ).conversation


class M5ChildChildModerationServiceTests(
    ChildChildModerationFixtureMixin,
    TestCase,
):
    fixture_prefix = "m5.cc.service"

    def setUp(self):
        self.provider = EnvKeyProvider()

    def _send(
        self,
        *,
        body,
        client_message_id=None,
        before_create=None,
    ):
        return send_message(
            conversation_id=self.conversation.pk,
            sender=self.child_a,
            body=body,
            client_message_id=(
                client_message_id or uuid.uuid4()
            ),
            key_provider=self.provider,
            before_create=before_create,
        )

    def test_m5cc_001_allow_persists_linked_decision(self):
        result = self._send(
            body="Hola, ¿cómo estás?",
        )

        decision = ModerationDecision.objects.get(
            message=result.message,
        )

        self.assertTrue(result.created)
        self.assertEqual(
            decision.policy_scope,
            PolicyScope.CHILD_TO_CHILD,
        )
        self.assertEqual(
            decision.delivery_decision,
            DeliveryDecision.ALLOW,
        )
        self.assertEqual(
            decision.protection_level,
            ProtectionLevel.NONE,
        )
        self.assertEqual(
            decision.sender_id,
            self.child_a.pk,
        )
        self.assertEqual(
            decision.client_message_id,
            result.message.client_message_id,
        )
        self.assertFalse(
            decision.signals.exists()
        )

    def test_m5cc_002_priority_flag_delivers_message(self):
        result = self._send(
            body="Me dijo: te voy a matar",
        )

        decision = ModerationDecision.objects.get(
            message=result.message,
        )

        self.assertTrue(result.created)
        self.assertEqual(
            decision.delivery_decision,
            DeliveryDecision.ALLOW_WITH_FLAG,
        )
        self.assertEqual(
            decision.protection_level,
            ProtectionLevel.PRIORITY_SIGNAL,
        )

        self.assertTrue(
            decision.signals.filter(
                rule_code=(
                    "VULNERABILITY_THREAT_RECEIVED_V1"
                ),
                protection_level=(
                    ProtectionLevel.PRIORITY_SIGNAL
                ),
            ).exists()
        )

        self.conversation.refresh_from_db()

        self.assertEqual(
            result.message.sequence,
            1,
        )
        self.assertEqual(
            self.conversation.next_message_sequence,
            2,
        )

    def test_m5cc_003_block_has_no_message_key_sequence_or_realtime(
        self,
    ):
        client_message_id = uuid.uuid4()

        with patch(
            "modules.messaging.services."
            "dispatch_message_created"
        ) as dispatch:
            with self.captureOnCommitCallbacks(
                execute=True
            ) as callbacks:
                with self.assertRaises(
                    MessageBlockedError
                ):
                    self._send(
                        body="Te voy a matar",
                        client_message_id=(
                            client_message_id
                        ),
                    )

        decision = ModerationDecision.objects.get(
            sender=self.child_a,
            client_message_id=client_message_id,
        )

        self.assertEqual(
            decision.delivery_decision,
            DeliveryDecision.BLOCK,
        )
        self.assertEqual(
            decision.policy_scope,
            PolicyScope.CHILD_TO_CHILD,
        )
        self.assertIsNone(
            decision.message_id
        )
        self.assertTrue(
            decision.signals.filter(
                rule_code="THREAT_DIRECT_KILL_V1",
            ).exists()
        )

        self.assertEqual(
            Message.objects.count(),
            0,
        )
        self.assertEqual(
            ConversationKey.objects.filter(
                conversation=self.conversation,
            ).count(),
            0,
        )

        self.conversation.refresh_from_db()

        self.assertEqual(
            self.conversation.next_message_sequence,
            1,
        )
        # BLOCK no genera realtime, pero desde M6 agenda
        # exactamente un procesamiento Risk post-commit.
        self.assertEqual(
            len(callbacks),
            1,
        )
        dispatch.assert_not_called()

    def test_m6cc_001_allow_processes_risk_only_post_commit(
        self,
    ):
        with patch(
            "modules.risk.integration."
            "process_moderation_decision"
        ) as processor, patch(
            "modules.messaging.services."
            "dispatch_message_created"
        ) as dispatch:
            with self.captureOnCommitCallbacks(
                execute=True
            ) as callbacks:
                result = self._send(
                    body="Hola, ¿cómo estás?",
                )

                decision = (
                    ModerationDecision.objects.get(
                        message=result.message,
                    )
                )

                # Todavía estamos dentro del bloque que captura
                # callbacks: Risk y realtime deben seguir diferidos.
                processor.assert_not_called()
                dispatch.assert_not_called()

            processor.assert_called_once_with(
                decision.pk
            )
            dispatch.assert_called_once()

        self.assertTrue(result.created)
        self.assertEqual(
            len(callbacks),
            2,
        )

    def test_m6cc_001b_allow_without_signals_is_safe_for_real_risk(
        self,
    ):
        with patch(
            "modules.messaging.services."
            "dispatch_message_created"
        ):
            with self.captureOnCommitCallbacks(
                execute=True
            ):
                result = self._send(
                    body="Hola, ¿cómo estás?",
                )

        decision = ModerationDecision.objects.get(
            message=result.message,
        )

        self.assertFalse(
            decision.signals.exists()
        )

        from modules.risk.models import (
            RiskAssessment,
            RiskEvidence,
        )

        self.assertFalse(
            RiskEvidence.objects.filter(
                source_signal__decision=decision
            ).exists()
        )

        self.assertFalse(
            RiskAssessment.objects.filter(
                trigger_decision=decision
            ).exists()
        )

    def test_m6cc_002_block_processes_risk_post_commit_without_realtime(
        self,
    ):
        client_message_id = uuid.uuid4()

        with patch(
            "modules.risk.integration."
            "process_moderation_decision"
        ) as processor, patch(
            "modules.messaging.services."
            "dispatch_message_created"
        ) as dispatch:
            with self.captureOnCommitCallbacks(
                execute=True
            ) as callbacks:
                with self.assertRaises(
                    MessageBlockedError
                ):
                    self._send(
                        body="Te voy a matar",
                        client_message_id=(
                            client_message_id
                        ),
                    )

                processor.assert_not_called()
                dispatch.assert_not_called()

            decision = (
                ModerationDecision.objects.get(
                    sender=self.child_a,
                    client_message_id=(
                        client_message_id
                    ),
                )
            )

            processor.assert_called_once_with(
                decision.pk
            )
            dispatch.assert_not_called()

        self.assertEqual(
            len(callbacks),
            1,
        )
        self.assertEqual(
            decision.delivery_decision,
            DeliveryDecision.BLOCK,
        )
        self.assertIsNone(
            decision.message_id
        )

    def test_m6cc_003_risk_failure_does_not_rollback_m5(
        self,
    ):
        client_message_id = uuid.uuid4()

        with patch(
            "modules.risk.integration."
            "process_moderation_decision",
            side_effect=RiskStateError(
                "forced post-commit Risk failure"
            ),
        ), patch(
            "modules.risk.integration.logger"
        ) as risk_logger, patch(
            "modules.messaging.services."
            "dispatch_message_created"
        ):
            with self.captureOnCommitCallbacks(
                execute=True
            ):
                result = self._send(
                    body="Me dijo: te voy a matar",
                    client_message_id=(
                        client_message_id
                    ),
                )

        self.assertTrue(result.created)

        self.assertTrue(
            Message.objects.filter(
                pk=result.message.pk
            ).exists()
        )

        decision = (
            ModerationDecision.objects.get(
                sender=self.child_a,
                client_message_id=(
                    client_message_id
                ),
            )
        )

        self.assertEqual(
            decision.message_id,
            result.message.pk,
        )
        self.assertEqual(
            decision.delivery_decision,
            DeliveryDecision.ALLOW_WITH_FLAG,
        )
        self.assertEqual(
            decision.protection_level,
            ProtectionLevel.PRIORITY_SIGNAL,
        )

        self.assertTrue(
            ModerationSignal.objects.filter(
                decision=decision,
                rule_code=(
                    "VULNERABILITY_THREAT_RECEIVED_V1"
                ),
            ).exists()
        )

        risk_logger.error.assert_called_once()

    def test_m6cc_004_m5_replay_does_not_schedule_risk_again(
        self,
    ):
        client_message_id = uuid.uuid4()
        body = "Me dijo: te voy a matar"

        with patch(
            "modules.risk.integration."
            "process_moderation_decision"
        ), patch(
            "modules.messaging.services."
            "dispatch_message_created"
        ):
            with self.captureOnCommitCallbacks(
                execute=True
            ):
                first = self._send(
                    body=body,
                    client_message_id=(
                        client_message_id
                    ),
                )

        with patch(
            "modules.messaging.services."
            "schedule_risk_after_commit"
        ) as scheduler, patch(
            "modules.messaging.services."
            "dispatch_message_created"
        ) as dispatch:
            second = self._send(
                body=body,
                client_message_id=(
                    client_message_id
                ),
            )

        self.assertTrue(first.created)
        self.assertFalse(second.created)
        self.assertEqual(
            first.message.pk,
            second.message.pk,
        )

        scheduler.assert_not_called()
        dispatch.assert_not_called()

        self.assertEqual(
            ModerationDecision.objects.filter(
                sender=self.child_a,
                client_message_id=(
                    client_message_id
                ),
            ).count(),
            1,
        )

    def test_m5cc_004_blocked_replay_survives_revocation_and_skips_quota(
        self,
    ):
        client_message_id = uuid.uuid4()
        before_create = Mock()

        with self.assertRaises(
            MessageBlockedError
        ):
            self._send(
                body="Te voy a matar",
                client_message_id=client_message_id,
                before_create=before_create,
            )

        self.assertEqual(
            before_create.call_count,
            1,
        )

        revoke_contact_relationship(
            guardian=self.primary_a,
            relationship_id=self.relationship.pk,
        )

        with self.assertRaises(
            MessageBlockedError
        ):
            self._send(
                body="Te voy a matar",
                client_message_id=client_message_id,
                before_create=before_create,
            )

        self.assertEqual(
            before_create.call_count,
            1,
        )
        self.assertEqual(
            ModerationDecision.objects.filter(
                sender=self.child_a,
                client_message_id=client_message_id,
            ).count(),
            1,
        )
        self.assertEqual(
            Message.objects.count(),
            0,
        )

    def test_m5cc_005_blocked_replay_changed_body_conflicts(
        self,
    ):
        client_message_id = uuid.uuid4()

        with self.assertRaises(
            MessageBlockedError
        ):
            self._send(
                body="Te voy a matar",
                client_message_id=client_message_id,
            )

        with self.assertRaises(
            IdempotencyConflictError
        ):
            self._send(
                body="Contenido diferente",
                client_message_id=client_message_id,
            )

        self.assertEqual(
            ModerationDecision.objects.filter(
                sender=self.child_a,
                client_message_id=client_message_id,
            ).count(),
            1,
        )
        self.assertEqual(
            Message.objects.count(),
            0,
        )

    def test_m5cc_006_pre_m5_message_replay_remains_compatible(
        self,
    ):
        client_message_id = uuid.uuid4()
        body = "Mensaje histórico pre-M5"
        message_id = uuid.uuid4()

        with transaction.atomic():
            key = _get_or_create_active_key(
                conversation=self.conversation,
                key_provider=self.provider,
            )

            dek = unwrap_dek(
                wrapped_dek=bytes(key.wrapped_dek),
                nonce=bytes(key.wrap_nonce),
                conversation_key_id=key.pk,
                conversation_id=(
                    self.conversation.pk
                ),
                key_version=key.version,
                kek_version=key.kek_version,
                key_provider=self.provider,
            )

            encrypted = encrypt_message(
                plaintext=body,
                dek=dek,
                message_id=message_id,
                conversation_id=(
                    self.conversation.pk
                ),
                sender_id=self.child_a.pk,
                authorization_relationship_id=(
                    self.relationship.pk
                ),
                client_message_id=client_message_id,
                conversation_key_id=key.pk,
            )

            historical = Message.objects.create(
                id=message_id,
                conversation=self.conversation,
                sequence=1,
                sender=self.child_a,
                authorization_relationship=(
                    self.relationship
                ),
                client_message_id=client_message_id,
                conversation_key=key,
                ciphertext=encrypted.ciphertext,
                nonce=encrypted.nonce,
            )

            self.conversation.next_message_sequence = 2
            self.conversation.save(
                update_fields=[
                    "next_message_sequence",
                ]
            )

        before_create = Mock()

        replay = self._send(
            body=body,
            client_message_id=client_message_id,
            before_create=before_create,
        )

        self.assertFalse(
            replay.created
        )
        self.assertEqual(
            replay.message.pk,
            historical.pk,
        )
        before_create.assert_not_called()

        self.assertFalse(
            ModerationDecision.objects.filter(
                sender=self.child_a,
                client_message_id=client_message_id,
            ).exists()
        )

    def test_m5cc_007_outer_rollback_removes_message_and_moderation(
        self,
    ):
        original_save = self.conversation.__class__.save

        def fail_after_message_insert(
            instance,
            *args,
            **kwargs,
        ):
            if (
                instance.pk == self.conversation.pk
                and instance.next_message_sequence == 2
            ):
                raise RuntimeError(
                    "fallo simulado antes del commit"
                )

            return original_save(
                instance,
                *args,
                **kwargs,
            )

        with patch.object(
            self.conversation.__class__,
            "save",
            new=fail_after_message_insert,
        ):
            with self.assertRaises(
                RuntimeError
            ):
                self._send(
                    body="Mensaje permitido",
                )

        self.assertEqual(
            Message.objects.count(),
            0,
        )
        self.assertEqual(
            ModerationDecision.objects.count(),
            0,
        )
        self.assertEqual(
            ModerationSignal.objects.count(),
            0,
        )

        self.conversation.refresh_from_db()

        self.assertEqual(
            self.conversation.next_message_sequence,
            1,
        )


class M5ChildChildModerationHTTPTests(
    ChildChildModerationFixtureMixin,
    TestCase,
):
    fixture_prefix = "m5.cc.http"

    def setUp(self):
        self.client = APIClient()

        throttle = patch(
            "modules.messaging.api.throttling._consume"
        )
        throttle.start()
        self.addCleanup(throttle.stop)

        access = AccessToken.for_user(
            self.child_a
        )
        self.client.credentials(
            HTTP_AUTHORIZATION=f"Bearer {access}"
        )

        self.url = reverse(
            "messaging:conversation-messages",
            kwargs={
                "conversation_id": (
                    self.conversation.pk
                ),
            },
        )

    def _post(
        self,
        *,
        body,
        client_message_id,
    ):
        return self.client.post(
            self.url,
            {
                "client_message_id": str(
                    client_message_id
                ),
                "body": body,
            },
            format="json",
        )

    def test_m5cc_http_001_block_returns_safe_422(
        self,
    ):
        client_message_id = uuid.uuid4()

        response = self._post(
            body="Te voy a matar",
            client_message_id=client_message_id,
        )

        self.assertEqual(
            response.status_code,
            422,
            response.data,
        )
        self.assertEqual(
            response.data,
            {
                "error": {
                    "code": "message_blocked",
                    "detail": (
                        "El mensaje no se envió por las "
                        "reglas de seguridad del chat."
                    ),
                }
            },
        )

        self.assertEqual(
            Message.objects.count(),
            0,
        )
        self.assertEqual(
            ModerationDecision.objects.filter(
                sender=self.child_a,
                client_message_id=client_message_id,
                delivery_decision=(
                    DeliveryDecision.BLOCK
                ),
            ).count(),
            1,
        )

        self.assertEqual(
            response["Cache-Control"],
            "no-store, no-cache, max-age=0",
        )
        self.assertEqual(
            response["Pragma"],
            "no-cache",
        )

    def test_m5cc_http_002_blocked_replay_is_same_422_without_duplicate(
        self,
    ):
        client_message_id = uuid.uuid4()

        first = self._post(
            body="Te voy a matar",
            client_message_id=client_message_id,
        )
        second = self._post(
            body="Te voy a matar",
            client_message_id=client_message_id,
        )

        self.assertEqual(
            first.status_code,
            422,
        )
        self.assertEqual(
            second.status_code,
            422,
        )
        self.assertEqual(
            first.data,
            second.data,
        )

        self.assertEqual(
            ModerationDecision.objects.filter(
                sender=self.child_a,
                client_message_id=client_message_id,
            ).count(),
            1,
        )
        self.assertEqual(
            Message.objects.count(),
            0,
        )

    def test_m5cc_http_003_blocked_replay_changed_body_is_409(
        self,
    ):
        client_message_id = uuid.uuid4()

        blocked = self._post(
            body="Te voy a matar",
            client_message_id=client_message_id,
        )

        conflict = self._post(
            body="Contenido diferente",
            client_message_id=client_message_id,
        )

        self.assertEqual(
            blocked.status_code,
            422,
        )
        self.assertEqual(
            conflict.status_code,
            409,
            conflict.data,
        )
        self.assertEqual(
            conflict.data["error"]["code"],
            "idempotency_conflict",
        )

        self.assertEqual(
            ModerationDecision.objects.filter(
                sender=self.child_a,
                client_message_id=client_message_id,
            ).count(),
            1,
        )
        self.assertEqual(
            Message.objects.count(),
            0,
        )

    def test_m5cc_http_004_moderation_configuration_failure_is_503(
        self,
    ):
        client_message_id = uuid.uuid4()

        with patch(
            "modules.messaging.services."
            "persist_moderation_decision",
            side_effect=ModerationConfigurationError(
                "secret interno que no debe exponerse"
            ),
        ):
            response = self._post(
                body="Mensaje permitido",
                client_message_id=client_message_id,
            )

        self.assertEqual(
            response.status_code,
            503,
            response.data,
        )
        self.assertEqual(
            response.data,
            {
                "error": {
                    "code": "service_unavailable",
                    "detail": (
                        "No se pudo completar la operación."
                    ),
                }
            },
        )
        self.assertNotIn(
            "secret interno",
            str(response.data),
        )

        self.assertEqual(
            Message.objects.count(),
            0,
        )
        self.assertEqual(
            ModerationDecision.objects.count(),
            0,
        )
        self.assertEqual(
            ConversationKey.objects.filter(
                conversation=self.conversation,
            ).count(),
            0,
        )

        self.conversation.refresh_from_db()

        self.assertEqual(
            self.conversation.next_message_sequence,
            1,
        )

    def test_m5cc_http_005_moderation_state_failure_is_500(
        self,
    ):
        client_message_id = uuid.uuid4()

        with patch(
            "modules.messaging.services."
            "persist_moderation_decision",
            side_effect=ModerationStateError(
                "estado interno que no debe exponerse"
            ),
        ):
            response = self._post(
                body="Mensaje permitido",
                client_message_id=client_message_id,
            )

        self.assertEqual(
            response.status_code,
            500,
            response.data,
        )
        self.assertEqual(
            response.data,
            {
                "error": {
                    "code": "internal_error",
                    "detail": (
                        "No se pudo completar la operación."
                    ),
                }
            },
        )
        self.assertNotIn(
            "estado interno",
            str(response.data),
        )

        self.assertEqual(
            Message.objects.count(),
            0,
        )
        self.assertEqual(
            ModerationDecision.objects.count(),
            0,
        )

        self.conversation.refresh_from_db()

        self.assertEqual(
            self.conversation.next_message_sequence,
            1,
        )
