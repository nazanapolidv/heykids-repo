import uuid
from unittest.mock import Mock, patch

from django.db import transaction
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import AccessToken

from modules.accounts.models import User
from modules.contacts.adult_models import (
    AdultContactRelationship,
    AdultContactRelationshipStatus,
    AdultContactRequest,
)
from modules.families.models import (
    Family,
    FamilyMembership,
    GuardianRelationship,
    GuardianRole,
    RelationshipStatus,
)
from modules.messaging.adult_conversation_services import (
    resolve_child_adult_conversation,
)
from modules.messaging.adult_message_services import (
    send_child_adult_message,
)
from modules.messaging.crypto import (
    EnvKeyProvider,
    encrypt_message_for_authorization,
    unwrap_dek,
)
from modules.messaging.exceptions import (
    CommunicationUnavailableError,
    IdempotencyConflictError,
    MessageBlockedError,
)
from modules.messaging.models import (
    Conversation,
    ConversationKey,
    Message,
)
from modules.messaging.services import (
    _get_or_create_active_key,
)
from modules.moderation.enums import (
    DeliveryDecision,
    PolicyScope,
    ProtectionLevel,
)
from modules.moderation.models import (
    ModerationDecision,
    ModerationSignal,
)


class ChildAdultModerationFixtureMixin:
    def create_fixture(self, *, prefix):
        self.primary = User.objects.create_adult(
            email=f"{prefix}.primary@example.com",
            alias=f"{prefix}.primary",
            password="SecurePassword123!",
        )
        self.secondary = User.objects.create_adult(
            email=f"{prefix}.secondary@example.com",
            alias=f"{prefix}.secondary",
            password="SecurePassword123!",
        )
        self.adult = User.objects.create_adult(
            email=f"{prefix}.adult@example.com",
            alias=f"{prefix}.adult",
            password="SecurePassword123!",
        )
        self.child = User.objects.create_child(
            alias=f"{prefix}.child",
        )

        self.family = Family.objects.create(
            name=f"{prefix} family",
            created_by=self.primary,
        )

        for user in (
            self.primary,
            self.secondary,
            self.child,
        ):
            FamilyMembership.objects.create(
                family=self.family,
                user=user,
            )

        self.guardian = (
            GuardianRelationship.objects.create(
                family=self.family,
                guardian=self.primary,
                child=self.child,
                role=GuardianRole.PRIMARY,
                created_by=self.primary,
            )
        )

    def double_guardianship(self):
        return GuardianRelationship.objects.create(
            family=self.family,
            guardian=self.secondary,
            child=self.child,
            role=GuardianRole.SECONDARY,
            created_by=self.primary,
        )

    def authorized_adult(self):
        now = timezone.now()

        request = AdultContactRequest.objects.create(
            family=self.family,
            child=self.child,
            adult=self.adult,
            requested_by=self.primary,
            operation="ADD",
            status="APPROVED",
            adult_decision="ACCEPTED",
            adult_decided_at=now,
            resolved_at=now,
        )

        return AdultContactRelationship.objects.create(
            child=self.child,
            adult=self.adult,
            source_request=request,
        )

    def resolve_guardian_conversation(self):
        return resolve_child_adult_conversation(
            child=self.child,
            adult_id=self.primary.pk,
        ).conversation

    def resolve_authorized_adult_conversation(self):
        return resolve_child_adult_conversation(
            child=self.child,
            adult_id=self.adult.pk,
        ).conversation

    def send(
        self,
        conversation,
        *,
        sender=None,
        body="Hola",
        client_message_id=None,
        before_create=None,
    ):
        return send_child_adult_message(
            conversation_id=conversation.pk,
            sender=sender or self.child,
            body=body,
            client_message_id=(
                client_message_id or uuid.uuid4()
            ),
            before_create=before_create,
        )

    def create_pre_m5_message(
        self,
        *,
        conversation,
        sender,
        body,
        client_message_id,
        aad_version,
        relationship_field,
        relationship,
    ):
        provider = EnvKeyProvider()

        with transaction.atomic():
            key = _get_or_create_active_key(
                conversation=conversation,
                key_provider=provider,
            )

            dek = unwrap_dek(
                wrapped_dek=bytes(key.wrapped_dek),
                nonce=bytes(key.wrap_nonce),
                conversation_key_id=key.pk,
                conversation_id=conversation.pk,
                key_version=key.version,
                kek_version=key.kek_version,
                key_provider=provider,
            )

            message_id = uuid.uuid4()

            source_id_kw = {
                f"{relationship_field}_id": relationship.pk,
            }

            encrypted = encrypt_message_for_authorization(
                plaintext=body,
                dek=dek,
                aad_version=aad_version,
                message_id=message_id,
                conversation_id=conversation.pk,
                sender_id=sender.pk,
                client_message_id=client_message_id,
                conversation_key_id=key.pk,
                **source_id_kw,
            )

            source_model_kw = {
                relationship_field: relationship,
            }

            message = Message.objects.create(
                id=message_id,
                conversation=conversation,
                sequence=conversation.next_message_sequence,
                sender=sender,
                client_message_id=client_message_id,
                conversation_key=key,
                aad_version=aad_version,
                ciphertext=encrypted.ciphertext,
                nonce=encrypted.nonce,
                **source_model_kw,
            )

            conversation.next_message_sequence += 1
            conversation.save(
                update_fields=[
                    "next_message_sequence",
                ]
            )

        return message


class M5ChildAdultModerationServiceTests(
    ChildAdultModerationFixtureMixin,
    TestCase,
):
    def setUp(self):
        self.create_fixture(
            prefix=f"m5.ca.s.{uuid.uuid4().hex[:8]}"
        )

    def test_m5ca_001_guardian_directions_persist_correct_scopes(
        self,
    ):
        conversation = self.resolve_guardian_conversation()

        child_result = self.send(
            conversation,
            sender=self.child,
            body="Hola tutor",
        )
        guardian_result = self.send(
            conversation,
            sender=self.primary,
            body="Hola hijo",
        )

        child_decision = ModerationDecision.objects.get(
            message=child_result.message,
        )
        guardian_decision = ModerationDecision.objects.get(
            message=guardian_result.message,
        )

        self.assertEqual(
            child_decision.policy_scope,
            PolicyScope.CHILD_TO_GUARDIAN,
        )
        self.assertEqual(
            guardian_decision.policy_scope,
            PolicyScope.GUARDIAN_TO_CHILD,
        )

        self.assertEqual(
            child_decision.delivery_decision,
            DeliveryDecision.ALLOW,
        )
        self.assertEqual(
            guardian_decision.delivery_decision,
            DeliveryDecision.ALLOW,
        )

        self.assertEqual(
            child_result.message.aad_version,
            2,
        )
        self.assertEqual(
            guardian_result.message.aad_version,
            2,
        )

        self.assertEqual(
            child_result.message.guardian_relationship_id,
            self.guardian.pk,
        )
        self.assertEqual(
            guardian_result.message.guardian_relationship_id,
            self.guardian.pk,
        )

    def test_m5ca_002_authorized_adult_directions_persist_correct_scopes(
        self,
    ):
        self.double_guardianship()
        relation = self.authorized_adult()

        conversation = (
            self.resolve_authorized_adult_conversation()
        )

        child_result = self.send(
            conversation,
            sender=self.child,
            body="Hola adulto autorizado",
        )
        adult_result = self.send(
            conversation,
            sender=self.adult,
            body="Hola menor",
        )

        child_decision = ModerationDecision.objects.get(
            message=child_result.message,
        )
        adult_decision = ModerationDecision.objects.get(
            message=adult_result.message,
        )

        self.assertEqual(
            child_decision.policy_scope,
            PolicyScope.CHILD_TO_AUTHORIZED_ADULT,
        )
        self.assertEqual(
            adult_decision.policy_scope,
            PolicyScope.AUTHORIZED_ADULT_TO_CHILD,
        )

        self.assertEqual(
            child_result.message.aad_version,
            3,
        )
        self.assertEqual(
            adult_result.message.aad_version,
            3,
        )

        self.assertEqual(
            child_result.message.adult_contact_relationship_id,
            relation.pk,
        )
        self.assertEqual(
            adult_result.message.adult_contact_relationship_id,
            relation.pk,
        )

    def test_m5ca_003_child_vulnerability_is_flagged_and_delivered(
        self,
    ):
        conversation = self.resolve_guardian_conversation()

        result = self.send(
            conversation,
            sender=self.child,
            body="Me dijo: te voy a matar",
        )

        decision = ModerationDecision.objects.get(
            message=result.message,
        )

        self.assertEqual(
            decision.policy_scope,
            PolicyScope.CHILD_TO_GUARDIAN,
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
            decision.signals.filter(
                rule_code=(
                    "VULNERABILITY_THREAT_RECEIVED_V1"
                ),
                protection_level=(
                    ProtectionLevel.PRIORITY_SIGNAL
                ),
            ).exists()
        )

    def test_m5ca_004_block_creates_only_decision_and_signals(
        self,
    ):
        conversation = self.resolve_guardian_conversation()
        identifier = uuid.uuid4()

        with patch(
            "modules.messaging.adult_message_services."
            "dispatch_message_created"
        ) as dispatch:
            with self.captureOnCommitCallbacks(
                execute=True
            ) as callbacks:
                with self.assertRaises(
                    MessageBlockedError
                ):
                    self.send(
                        conversation,
                        sender=self.child,
                        body="Te voy a matar",
                        client_message_id=identifier,
                    )

        decision = ModerationDecision.objects.get(
            sender=self.child,
            client_message_id=identifier,
        )

        self.assertEqual(
            decision.delivery_decision,
            DeliveryDecision.BLOCK,
        )
        self.assertEqual(
            decision.policy_scope,
            PolicyScope.CHILD_TO_GUARDIAN,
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
                conversation=conversation,
            ).count(),
            0,
        )

        conversation.refresh_from_db()

        self.assertEqual(
            conversation.next_message_sequence,
            1,
        )
        # BLOCK no genera realtime, pero desde M6 agenda
        # exactamente un procesamiento Risk post-commit.
        self.assertEqual(
            len(callbacks),
            1,
        )
        dispatch.assert_not_called()

    def test_m6ca_001_allow_processes_risk_only_post_commit(
        self,
    ):
        conversation = self.resolve_guardian_conversation()

        with patch(
            "modules.risk.integration."
            "process_moderation_decision"
        ) as processor, patch(
            "modules.messaging.adult_message_services."
            "dispatch_message_created"
        ) as dispatch:
            with self.captureOnCommitCallbacks(
                execute=True
            ) as callbacks:
                result = self.send(
                    conversation,
                    sender=self.child,
                    body="Hola tutor",
                )

                decision = (
                    ModerationDecision.objects.get(
                        message=result.message,
                    )
                )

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

    def test_m6ca_002_block_processes_risk_post_commit_without_realtime(
        self,
    ):
        conversation = self.resolve_guardian_conversation()
        identifier = uuid.uuid4()

        with patch(
            "modules.risk.integration."
            "process_moderation_decision"
        ) as processor, patch(
            "modules.messaging.adult_message_services."
            "dispatch_message_created"
        ) as dispatch:
            with self.captureOnCommitCallbacks(
                execute=True
            ) as callbacks:
                with self.assertRaises(
                    MessageBlockedError
                ):
                    self.send(
                        conversation,
                        sender=self.child,
                        body="Te voy a matar",
                        client_message_id=identifier,
                    )

                processor.assert_not_called()
                dispatch.assert_not_called()

            decision = (
                ModerationDecision.objects.get(
                    sender=self.child,
                    client_message_id=identifier,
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

    def test_m6ca_003_risk_failure_does_not_rollback_m5(
        self,
    ):
        conversation = self.resolve_guardian_conversation()
        identifier = uuid.uuid4()

        with patch(
            "modules.risk.integration."
            "process_moderation_decision",
            side_effect=RuntimeError(
                "forced post-commit Risk failure"
            ),
        ), patch(
            "modules.risk.integration.logger"
        ) as risk_logger, patch(
            "modules.messaging.adult_message_services."
            "dispatch_message_created"
        ):
            with self.captureOnCommitCallbacks(
                execute=True
            ):
                result = self.send(
                    conversation,
                    sender=self.child,
                    body="Me dijo: te voy a matar",
                    client_message_id=identifier,
                )

        self.assertTrue(result.created)

        self.assertTrue(
            Message.objects.filter(
                pk=result.message.pk
            ).exists()
        )

        decision = (
            ModerationDecision.objects.get(
                sender=self.child,
                client_message_id=identifier,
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
            decision.signals.filter(
                rule_code=(
                    "VULNERABILITY_THREAT_RECEIVED_V1"
                ),
            ).exists()
        )

        risk_logger.error.assert_called_once()
        risk_logger.exception.assert_not_called()

    def test_m6ca_004_m5_replay_does_not_schedule_risk_again(
        self,
    ):
        conversation = self.resolve_guardian_conversation()
        identifier = uuid.uuid4()
        body = "Me dijo: te voy a matar"

        with patch(
            "modules.risk.integration."
            "process_moderation_decision"
        ), patch(
            "modules.messaging.adult_message_services."
            "dispatch_message_created"
        ):
            with self.captureOnCommitCallbacks(
                execute=True
            ):
                first = self.send(
                    conversation,
                    sender=self.child,
                    body=body,
                    client_message_id=identifier,
                )

        with patch(
            "modules.messaging.adult_message_services."
            "schedule_risk_after_commit"
        ) as scheduler, patch(
            "modules.messaging.adult_message_services."
            "dispatch_message_created"
        ) as dispatch:
            second = self.send(
                conversation,
                sender=self.child,
                body=body,
                client_message_id=identifier,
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
                sender=self.child,
                client_message_id=identifier,
            ).count(),
            1,
        )

    def test_m5ca_005_adult_blocked_replay_requires_current_permission(
        self,
    ):
        self.double_guardianship()
        relation = self.authorized_adult()

        conversation = (
            self.resolve_authorized_adult_conversation()
        )

        identifier = uuid.uuid4()
        before_create = Mock()

        with self.assertRaises(
            MessageBlockedError
        ):
            self.send(
                conversation,
                sender=self.adult,
                body="Te voy a matar",
                client_message_id=identifier,
                before_create=before_create,
            )

        self.assertEqual(
            before_create.call_count,
            1,
        )

        AdultContactRelationship.objects.filter(
            pk=relation.pk,
        ).update(
            status=(
                AdultContactRelationshipStatus.SUSPENDED
            ),
        )

        with self.assertRaises(
            CommunicationUnavailableError
        ):
            self.send(
                conversation,
                sender=self.adult,
                body="Te voy a matar",
                client_message_id=identifier,
                before_create=before_create,
            )

        self.assertEqual(
            before_create.call_count,
            1,
        )
        self.assertEqual(
            ModerationDecision.objects.filter(
                sender=self.adult,
                client_message_id=identifier,
            ).count(),
            1,
        )
        self.assertEqual(
            Message.objects.count(),
            0,
        )

    def test_m5ca_006_child_blocked_replay_survives_guardian_revocation(
        self,
    ):
        conversation = self.resolve_guardian_conversation()
        identifier = uuid.uuid4()
        before_create = Mock()

        with self.assertRaises(
            MessageBlockedError
        ):
            self.send(
                conversation,
                sender=self.child,
                body="Te voy a matar",
                client_message_id=identifier,
                before_create=before_create,
            )

        GuardianRelationship.objects.filter(
            pk=self.guardian.pk,
        ).update(
            status=RelationshipStatus.REVOKED,
            revoked_by=self.primary,
            revoked_at=timezone.now(),
        )

        with self.assertRaises(
            MessageBlockedError
        ):
            self.send(
                conversation,
                sender=self.child,
                body="Te voy a matar",
                client_message_id=identifier,
                before_create=before_create,
            )

        self.assertEqual(
            before_create.call_count,
            1,
        )
        self.assertEqual(
            ModerationDecision.objects.filter(
                sender=self.child,
                client_message_id=identifier,
            ).count(),
            1,
        )

    def test_m5ca_007_adult_replay_accepts_changed_current_authorization_source(
        self,
    ):
        self.double_guardianship()
        self.authorized_adult()

        conversation = (
            self.resolve_authorized_adult_conversation()
        )
        identifier = uuid.uuid4()

        first = self.send(
            conversation,
            sender=self.adult,
            body="Mensaje histórico autorizado",
            client_message_id=identifier,
        )

        original_decision = ModerationDecision.objects.get(
            message=first.message,
        )

        self.assertEqual(
            original_decision.policy_scope,
            PolicyScope.AUTHORIZED_ADULT_TO_CHILD,
        )
        self.assertEqual(
            first.message.aad_version,
            3,
        )

        FamilyMembership.objects.create(
            family=self.family,
            user=self.adult,
        )

        guardian = GuardianRelationship.objects.create(
            family=self.family,
            guardian=self.adult,
            child=self.child,
            role=GuardianRole.SECONDARY,
            created_by=self.primary,
        )

        replay = self.send(
            conversation,
            sender=self.adult,
            body="Mensaje histórico autorizado",
            client_message_id=identifier,
        )

        self.assertFalse(
            replay.created
        )
        self.assertEqual(
            replay.message.pk,
            first.message.pk,
        )

        original_decision.refresh_from_db()

        self.assertEqual(
            original_decision.policy_scope,
            PolicyScope.AUTHORIZED_ADULT_TO_CHILD,
        )
        self.assertEqual(
            original_decision.message.aad_version,
            3,
        )
        self.assertNotEqual(
            original_decision.message.guardian_relationship_id,
            guardian.pk,
        )

    def test_m5ca_008_pre_m5_child_guardian_replay_survives_revocation(
        self,
    ):
        conversation = self.resolve_guardian_conversation()
        identifier = uuid.uuid4()
        body = "Histórico pre-M5 guardian"

        historical = self.create_pre_m5_message(
            conversation=conversation,
            sender=self.child,
            body=body,
            client_message_id=identifier,
            aad_version=2,
            relationship_field=(
                "guardian_relationship"
            ),
            relationship=self.guardian,
        )

        self.assertFalse(
            ModerationDecision.objects.filter(
                sender=self.child,
                client_message_id=identifier,
            ).exists()
        )

        GuardianRelationship.objects.filter(
            pk=self.guardian.pk,
        ).update(
            status=RelationshipStatus.REVOKED,
            revoked_by=self.primary,
            revoked_at=timezone.now(),
        )

        replay = self.send(
            conversation,
            sender=self.child,
            body=body,
            client_message_id=identifier,
        )

        self.assertFalse(
            replay.created
        )
        self.assertEqual(
            replay.message.pk,
            historical.pk,
        )
        self.assertFalse(
            ModerationDecision.objects.filter(
                sender=self.child,
                client_message_id=identifier,
            ).exists()
        )

    def test_m5ca_009_pre_m5_adult_replay_still_requires_current_permission(
        self,
    ):
        self.double_guardianship()
        relation = self.authorized_adult()

        conversation = (
            self.resolve_authorized_adult_conversation()
        )

        identifier = uuid.uuid4()
        body = "Histórico pre-M5 adulto"

        historical = self.create_pre_m5_message(
            conversation=conversation,
            sender=self.adult,
            body=body,
            client_message_id=identifier,
            aad_version=3,
            relationship_field=(
                "adult_contact_relationship"
            ),
            relationship=relation,
        )

        AdultContactRelationship.objects.filter(
            pk=relation.pk,
        ).update(
            status=(
                AdultContactRelationshipStatus.SUSPENDED
            ),
        )

        with self.assertRaises(
            CommunicationUnavailableError
        ):
            self.send(
                conversation,
                sender=self.adult,
                body=body,
                client_message_id=identifier,
            )

        self.assertEqual(
            Message.objects.get().pk,
            historical.pk,
        )
        self.assertFalse(
            ModerationDecision.objects.exists()
        )

    def test_m5ca_010_outer_rollback_removes_message_and_moderation(
        self,
    ):
        conversation = self.resolve_guardian_conversation()

        original_save = Conversation.save

        def fail_after_message_insert(
            instance,
            *args,
            **kwargs,
        ):
            if (
                instance.pk == conversation.pk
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
            Conversation,
            "save",
            new=fail_after_message_insert,
        ):
            with self.assertRaises(
                RuntimeError
            ):
                self.send(
                    conversation,
                    sender=self.child,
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

        conversation.refresh_from_db()

        self.assertEqual(
            conversation.next_message_sequence,
            1,
        )


class M5ChildAdultModerationHTTPTests(
    ChildAdultModerationFixtureMixin,
    TestCase,
):
    def setUp(self):
        self.create_fixture(
            prefix=f"m5.ca.http.{uuid.uuid4().hex[:8]}"
        )

        self.client = APIClient()

        throttle = patch(
            "modules.messaging.api.throttling._consume"
        )
        throttle.start()
        self.addCleanup(throttle.stop)

        self.conversation = (
            self.resolve_guardian_conversation()
        )

        self.url = reverse(
            "messaging:adult-conversation-messages",
            kwargs={
                "conversation_id": (
                    self.conversation.pk
                ),
            },
        )

    def auth(self, user):
        self.client.credentials(
            HTTP_AUTHORIZATION=(
                f"Bearer {AccessToken.for_user(user)}"
            )
        )

    def post(
        self,
        *,
        sender,
        body,
        identifier,
    ):
        self.auth(sender)

        return self.client.post(
            self.url,
            {
                "body": body,
                "client_message_id": str(identifier),
            },
            format="json",
        )

    def assert_blocked(self, response):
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
            response["Cache-Control"],
            "no-store, no-cache, max-age=0",
        )
        self.assertEqual(
            response["Pragma"],
            "no-cache",
        )

    def test_m5ca_http_001_child_block_returns_safe_422(
        self,
    ):
        identifier = uuid.uuid4()

        response = self.post(
            sender=self.child,
            body="Te voy a matar",
            identifier=identifier,
        )

        self.assert_blocked(response)

        decision = ModerationDecision.objects.get(
            sender=self.child,
            client_message_id=identifier,
        )

        self.assertEqual(
            decision.policy_scope,
            PolicyScope.CHILD_TO_GUARDIAN,
        )
        self.assertEqual(
            decision.delivery_decision,
            DeliveryDecision.BLOCK,
        )
        self.assertIsNone(
            decision.message_id
        )
        self.assertEqual(
            Message.objects.count(),
            0,
        )

    def test_m5ca_http_002_guardian_block_returns_safe_422(
        self,
    ):
        identifier = uuid.uuid4()

        response = self.post(
            sender=self.primary,
            body="Te voy a matar",
            identifier=identifier,
        )

        self.assert_blocked(response)

        decision = ModerationDecision.objects.get(
            sender=self.primary,
            client_message_id=identifier,
        )

        self.assertEqual(
            decision.policy_scope,
            PolicyScope.GUARDIAN_TO_CHILD,
        )
        self.assertEqual(
            decision.delivery_decision,
            DeliveryDecision.BLOCK,
        )
        self.assertIsNone(
            decision.message_id
        )

    def test_m5ca_http_003_blocked_replay_changed_body_is_409(
        self,
    ):
        identifier = uuid.uuid4()

        blocked = self.post(
            sender=self.child,
            body="Te voy a matar",
            identifier=identifier,
        )

        conflict = self.post(
            sender=self.child,
            body="Contenido diferente",
            identifier=identifier,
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
                sender=self.child,
                client_message_id=identifier,
            ).count(),
            1,
        )
        self.assertEqual(
            Message.objects.count(),
            0,
        )
