import uuid
from unittest.mock import patch

from django.test import TestCase

from modules.accounts.models import User
from modules.families.models import (
    Family,
    FamilyMembership,
    GuardianRelationship,
    GuardianRole,
)
from modules.messaging.models import (
    Conversation,
    ConversationKey,
    ConversationType,
    Message,
)
from modules.moderation.dto import (
    ModerationDetection,
    ModerationEvaluation,
)
from modules.moderation.engine import combine_detections
from modules.moderation.enums import (
    DeliveryDecision,
    ModerationCategory,
    PolicyScope,
    ProtectionLevel,
)
from modules.moderation.exceptions import (
    FingerprintKeyUnavailableError,
    ModerationIdempotencyConflictError,
    ModerationStateError,
    ModerationValidationError,
)
from modules.moderation.models import (
    ModerationDecision,
    ModerationSignal,
)
from modules.moderation.services import (
    find_moderation_decision,
    persist_moderation_decision,
    resolve_moderation_replay,
)


KEY_V1 = b"a" * 32
KEY_V2 = b"b" * 32


class VersionedFingerprintKeyProvider:
    def __init__(
        self,
        *,
        current_version="test-v1",
        available_versions=None,
    ):
        self._current_version = current_version
        self.available_versions = (
            available_versions
            if available_versions is not None
            else {
                "test-v1": KEY_V1,
                "test-v2": KEY_V2,
            }
        )
        self.requested_versions = []

    @property
    def current_version(self):
        return self._current_version

    def get_key(self, version):
        self.requested_versions.append(version)

        if version not in self.available_versions:
            raise FingerprintKeyUnavailableError(
                "Versión no disponible."
            )

        return self.available_versions[version]


class ModerationServiceTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.guardian = User.objects.create_adult(
            email="m5.service.guardian@example.com",
            alias="m5.service.guardian",
            password="SecurePassword123!",
        )
        cls.other_adult = User.objects.create_adult(
            email="m5.service.other@example.com",
            alias="m5.service.other",
            password="SecurePassword123!",
        )
        cls.child = User.objects.create_child(
            alias="m5.service.child",
        )
        cls.other_child = User.objects.create_child(
            alias="m5.service.other.child",
        )

        cls.family = Family.objects.create(
            name="M5 Service Family",
            created_by=cls.guardian,
        )

        FamilyMembership.objects.create(
            family=cls.family,
            user=cls.guardian,
        )
        FamilyMembership.objects.create(
            family=cls.family,
            user=cls.child,
        )

        cls.guardian_relationship = (
            GuardianRelationship.objects.create(
                family=cls.family,
                guardian=cls.guardian,
                child=cls.child,
                role=GuardianRole.PRIMARY,
                created_by=cls.guardian,
            )
        )

        cls.conversation = Conversation.objects.create(
            conversation_type=ConversationType.CHILD_ADULT,
            child=cls.child,
            adult=cls.guardian,
        )

        cls.other_conversation = (
            Conversation.objects.create(
                conversation_type=(
                    ConversationType.CHILD_ADULT
                ),
                child=cls.other_child,
                adult=cls.other_adult,
            )
        )

        cls.key = ConversationKey.objects.create(
            conversation=cls.conversation,
            version=1,
            wrapped_dek=b"wrapped-dek-test",
            wrap_nonce=b"012345678901",
            kek_version="test-kek-v1",
        )

    def _provider(
        self,
        *,
        current_version="test-v1",
        available_versions=None,
    ):
        return VersionedFingerprintKeyProvider(
            current_version=current_version,
            available_versions=available_versions,
        )

    def _block_evaluation(self):
        return combine_detections(
            policy_scope=PolicyScope.CHILD_TO_GUARDIAN,
            detections=(
                ModerationDetection(
                    category=(
                        ModerationCategory
                        .THREATS_AND_INTIMIDATION
                    ),
                    rule_code="THREAT_TEST_V1",
                    delivery_effect=(
                        DeliveryDecision.BLOCK
                    ),
                    protection_level=(
                        ProtectionLevel.ORDINARY_SIGNAL
                    ),
                ),
            ),
        )

    def _flag_evaluation(self):
        return combine_detections(
            policy_scope=PolicyScope.CHILD_TO_GUARDIAN,
            detections=(
                ModerationDetection(
                    category=(
                        ModerationCategory
                        .CHILD_VULNERABILITY
                    ),
                    rule_code="HELP_TEST_V1",
                    delivery_effect=(
                        DeliveryDecision.ALLOW_WITH_FLAG
                    ),
                    protection_level=(
                        ProtectionLevel.PRIORITY_SIGNAL
                    ),
                ),
            ),
        )

    def _allow_evaluation(self):
        return combine_detections(
            policy_scope=PolicyScope.CHILD_TO_GUARDIAN,
            detections=(),
        )

    def _create_message(
        self,
        *,
        client_message_id=None,
        sender=None,
    ):
        return Message.objects.create(
            conversation=self.conversation,
            sequence=1,
            sender=sender or self.child,
            guardian_relationship=(
                self.guardian_relationship
            ),
            aad_version=2,
            client_message_id=(
                client_message_id or uuid.uuid4()
            ),
            conversation_key=self.key,
            ciphertext=b"ciphertext-test",
            nonce=b"012345678901",
        )

    def test_block_persists_decision_and_signal(self):
        client_message_id = uuid.uuid4()

        result = persist_moderation_decision(
            conversation=self.conversation,
            sender=self.child,
            client_message_id=client_message_id,
            normalized_body="Te voy a matar",
            evaluation=self._block_evaluation(),
            key_provider=self._provider(),
        )

        self.assertTrue(result.created)
        self.assertIsNone(result.decision.message_id)
        self.assertEqual(
            result.decision.delivery_decision,
            DeliveryDecision.BLOCK,
        )

        signal = ModerationSignal.objects.get(
            decision=result.decision
        )

        self.assertEqual(
            signal.rule_code,
            "THREAT_TEST_V1",
        )
        self.assertEqual(
            signal.delivery_effect,
            DeliveryDecision.BLOCK,
        )

    def test_allow_persists_message_without_signals(self):
        client_message_id = uuid.uuid4()
        message = self._create_message(
            client_message_id=client_message_id
        )

        result = persist_moderation_decision(
            conversation=self.conversation,
            sender=self.child,
            client_message_id=client_message_id,
            normalized_body="Hola",
            evaluation=self._allow_evaluation(),
            message=message,
            key_provider=self._provider(),
        )

        self.assertTrue(result.created)
        self.assertEqual(
            result.decision.message_id,
            message.pk,
        )
        self.assertEqual(
            result.decision.delivery_decision,
            DeliveryDecision.ALLOW,
        )
        self.assertFalse(
            result.decision.signals.exists()
        )

    def test_flag_persists_message_and_signal(self):
        client_message_id = uuid.uuid4()
        message = self._create_message(
            client_message_id=client_message_id
        )

        result = persist_moderation_decision(
            conversation=self.conversation,
            sender=self.child,
            client_message_id=client_message_id,
            normalized_body="Necesito ayuda",
            evaluation=self._flag_evaluation(),
            message=message,
            key_provider=self._provider(),
        )

        self.assertTrue(result.created)
        self.assertEqual(
            result.decision.message_id,
            message.pk,
        )
        self.assertEqual(
            result.decision.protection_level,
            ProtectionLevel.PRIORITY_SIGNAL,
        )
        self.assertEqual(
            result.decision.signals.count(),
            1,
        )

    def test_inconsistent_evaluation_is_rejected(self):
        inconsistent = ModerationEvaluation(
            policy_scope=PolicyScope.CHILD_TO_GUARDIAN,
            policy_version="m5-v1",
            delivery_decision=DeliveryDecision.ALLOW,
            protection_level=ProtectionLevel.NONE,
            detections=(
                ModerationDetection(
                    category=(
                        ModerationCategory
                        .THREATS_AND_INTIMIDATION
                    ),
                    rule_code="THREAT_TEST_V1",
                    delivery_effect=(
                        DeliveryDecision.BLOCK
                    ),
                    protection_level=(
                        ProtectionLevel.ORDINARY_SIGNAL
                    ),
                ),
            ),
        )

        with self.assertRaises(
            ModerationValidationError
        ):
            persist_moderation_decision(
                conversation=self.conversation,
                sender=self.child,
                client_message_id=uuid.uuid4(),
                normalized_body="body",
                evaluation=inconsistent,
                key_provider=self._provider(),
            )

        self.assertEqual(
            ModerationDecision.objects.count(),
            0,
        )

    def test_block_rejects_message_argument(self):
        client_message_id = uuid.uuid4()
        message = self._create_message(
            client_message_id=client_message_id
        )

        with self.assertRaises(
            ModerationValidationError
        ):
            persist_moderation_decision(
                conversation=self.conversation,
                sender=self.child,
                client_message_id=client_message_id,
                normalized_body="body",
                evaluation=self._block_evaluation(),
                message=message,
                key_provider=self._provider(),
            )

    def test_allow_requires_message_argument(self):
        with self.assertRaises(
            ModerationValidationError
        ):
            persist_moderation_decision(
                conversation=self.conversation,
                sender=self.child,
                client_message_id=uuid.uuid4(),
                normalized_body="Hola",
                evaluation=self._allow_evaluation(),
                key_provider=self._provider(),
            )

    def test_message_wrong_conversation_is_rejected(self):
        client_message_id = uuid.uuid4()
        message = self._create_message(
            client_message_id=client_message_id
        )

        with self.assertRaises(
            ModerationValidationError
        ):
            persist_moderation_decision(
                conversation=self.other_conversation,
                sender=self.child,
                client_message_id=client_message_id,
                normalized_body="Hola",
                evaluation=self._allow_evaluation(),
                message=message,
                key_provider=self._provider(),
            )

    def test_message_wrong_sender_is_rejected(self):
        client_message_id = uuid.uuid4()
        message = self._create_message(
            client_message_id=client_message_id
        )

        with self.assertRaises(
            ModerationValidationError
        ):
            persist_moderation_decision(
                conversation=self.conversation,
                sender=self.guardian,
                client_message_id=client_message_id,
                normalized_body="Hola",
                evaluation=self._allow_evaluation(),
                message=message,
                key_provider=self._provider(),
            )

    def test_message_wrong_client_id_is_rejected(self):
        message = self._create_message()

        with self.assertRaises(
            ModerationValidationError
        ):
            persist_moderation_decision(
                conversation=self.conversation,
                sender=self.child,
                client_message_id=uuid.uuid4(),
                normalized_body="Hola",
                evaluation=self._allow_evaluation(),
                message=message,
                key_provider=self._provider(),
            )

    def test_block_replay_same_body_returns_existing(self):
        client_message_id = uuid.uuid4()
        provider = self._provider()

        first = persist_moderation_decision(
            conversation=self.conversation,
            sender=self.child,
            client_message_id=client_message_id,
            normalized_body="Te voy a matar",
            evaluation=self._block_evaluation(),
            key_provider=provider,
        )

        replay = persist_moderation_decision(
            conversation=self.conversation,
            sender=self.child,
            client_message_id=client_message_id,
            normalized_body="Te voy a matar",
            evaluation=self._block_evaluation(),
            key_provider=provider,
        )

        self.assertFalse(replay.created)
        self.assertEqual(
            replay.decision.pk,
            first.decision.pk,
        )
        self.assertEqual(
            ModerationDecision.objects.count(),
            1,
        )
        self.assertEqual(
            ModerationSignal.objects.count(),
            1,
        )

    def test_replay_changed_body_conflicts(self):
        client_message_id = uuid.uuid4()
        provider = self._provider()

        first = persist_moderation_decision(
            conversation=self.conversation,
            sender=self.child,
            client_message_id=client_message_id,
            normalized_body="Te voy a matar",
            evaluation=self._block_evaluation(),
            key_provider=provider,
        )

        with self.assertRaises(
            ModerationIdempotencyConflictError
        ):
            resolve_moderation_replay(
                existing_decision=first.decision,
                requested_conversation_id=(
                    self.conversation.pk
                ),
                normalized_body="otro contenido",
                key_provider=provider,
            )

    def test_replay_changed_conversation_conflicts(self):
        client_message_id = uuid.uuid4()

        first = persist_moderation_decision(
            conversation=self.conversation,
            sender=self.child,
            client_message_id=client_message_id,
            normalized_body="Te voy a matar",
            evaluation=self._block_evaluation(),
            key_provider=self._provider(),
        )

        with self.assertRaises(
            ModerationIdempotencyConflictError
        ):
            resolve_moderation_replay(
                existing_decision=first.decision,
                requested_conversation_id=(
                    self.other_conversation.pk
                ),
                normalized_body="Te voy a matar",
                key_provider=self._provider(),
            )

    def test_replay_uses_historical_key_version(self):
        client_message_id = uuid.uuid4()

        initial_provider = self._provider(
            current_version="test-v1"
        )

        first = persist_moderation_decision(
            conversation=self.conversation,
            sender=self.child,
            client_message_id=client_message_id,
            normalized_body="Te voy a matar",
            evaluation=self._block_evaluation(),
            key_provider=initial_provider,
        )

        rotated_provider = self._provider(
            current_version="test-v2",
            available_versions={
                "test-v1": KEY_V1,
                "test-v2": KEY_V2,
            },
        )

        replay = resolve_moderation_replay(
            existing_decision=first.decision,
            requested_conversation_id=(
                self.conversation.pk
            ),
            normalized_body="Te voy a matar",
            key_provider=rotated_provider,
        )

        self.assertFalse(replay.created)
        self.assertEqual(
            replay.decision.pk,
            first.decision.pk,
        )
        self.assertIn(
            "test-v1",
            rotated_provider.requested_versions,
        )

    def test_replay_fails_if_historical_key_missing(self):
        client_message_id = uuid.uuid4()

        first = persist_moderation_decision(
            conversation=self.conversation,
            sender=self.child,
            client_message_id=client_message_id,
            normalized_body="Te voy a matar",
            evaluation=self._block_evaluation(),
            key_provider=self._provider(
                current_version="test-v1"
            ),
        )

        current_only_provider = self._provider(
            current_version="test-v2",
            available_versions={
                "test-v2": KEY_V2,
            },
        )

        with self.assertRaises(
            FingerprintKeyUnavailableError
        ):
            resolve_moderation_replay(
                existing_decision=first.decision,
                requested_conversation_id=(
                    self.conversation.pk
                ),
                normalized_body="Te voy a matar",
                key_provider=current_only_provider,
            )

    def test_block_rejects_preexisting_message_without_decision(self):
        client_message_id = uuid.uuid4()

        self._create_message(
            client_message_id=client_message_id
        )

        with self.assertRaises(
            ModerationStateError
        ):
            persist_moderation_decision(
                conversation=self.conversation,
                sender=self.child,
                client_message_id=client_message_id,
                normalized_body="Te voy a matar",
                evaluation=self._block_evaluation(),
                key_provider=self._provider(),
            )

        self.assertFalse(
            ModerationDecision.objects.filter(
                sender=self.child,
                client_message_id=client_message_id,
            ).exists()
        )

    def test_find_decision_uses_sender_and_client_id(self):
        client_message_id = uuid.uuid4()

        created = persist_moderation_decision(
            conversation=self.conversation,
            sender=self.child,
            client_message_id=client_message_id,
            normalized_body="Te voy a matar",
            evaluation=self._block_evaluation(),
            key_provider=self._provider(),
        )

        found = find_moderation_decision(
            sender_id=self.child.pk,
            client_message_id=client_message_id,
        )

        self.assertIsNotNone(found)
        self.assertEqual(
            found.pk,
            created.decision.pk,
        )

        self.assertIsNone(
            find_moderation_decision(
                sender_id=self.other_child.pk,
                client_message_id=client_message_id,
            )
        )

    def test_signal_failure_rolls_back_decision(self):
        client_message_id = uuid.uuid4()

        with patch(
            (
                "modules.moderation.services."
                "ModerationSignal.objects.bulk_create"
            ),
            side_effect=RuntimeError(
                "forced signal persistence failure"
            ),
        ):
            with self.assertRaises(RuntimeError):
                persist_moderation_decision(
                    conversation=self.conversation,
                    sender=self.child,
                    client_message_id=client_message_id,
                    normalized_body="Te voy a matar",
                    evaluation=self._block_evaluation(),
                    key_provider=self._provider(),
                )

        self.assertFalse(
            ModerationDecision.objects.filter(
                sender=self.child,
                client_message_id=client_message_id,
            ).exists()
        )

        self.assertEqual(
            ModerationSignal.objects.count(),
            0,
        )

    def test_replay_preserves_historical_policy(self):
        client_message_id = uuid.uuid4()
        provider = self._provider()

        first = persist_moderation_decision(
            conversation=self.conversation,
            sender=self.child,
            client_message_id=client_message_id,
            normalized_body="Te voy a matar",
            evaluation=self._block_evaluation(),
            key_provider=provider,
        )

        newer_evaluation = combine_detections(
            policy_scope=PolicyScope.CHILD_TO_GUARDIAN,
            policy_version="m5-v2",
            detections=(),
        )

        replay = persist_moderation_decision(
            conversation=self.conversation,
            sender=self.child,
            client_message_id=client_message_id,
            normalized_body="Te voy a matar",
            evaluation=newer_evaluation,
            key_provider=provider,
        )

        self.assertFalse(replay.created)
        self.assertEqual(
            replay.decision.pk,
            first.decision.pk,
        )
        self.assertEqual(
            replay.decision.delivery_decision,
            DeliveryDecision.BLOCK,
        )
        self.assertEqual(
            replay.decision.policy_version,
            "m5-v1",
        )
        self.assertEqual(
            ModerationDecision.objects.count(),
            1,
        )
        self.assertEqual(
            ModerationSignal.objects.count(),
            1,
        )
