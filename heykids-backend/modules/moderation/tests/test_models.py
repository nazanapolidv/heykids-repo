import uuid

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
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
from modules.moderation.enums import (
    DeliveryDecision,
    ModerationCategory,
    PolicyScope,
    ProtectionLevel,
)
from modules.moderation.models import (
    ModerationDecision,
    ModerationSignal,
)


class ModerationModelTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.guardian = User.objects.create_adult(
            email="m5.model.guardian@example.com",
            alias="m5.model.guardian",
            password="SecurePassword123!",
        )
        cls.other_adult = User.objects.create_adult(
            email="m5.model.other@example.com",
            alias="m5.model.other",
            password="SecurePassword123!",
        )
        cls.child = User.objects.create_child(
            alias="m5.model.child",
        )

        cls.family = Family.objects.create(
            name="M5 Model Family",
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

        cls.other_conversation = Conversation.objects.create(
            conversation_type=ConversationType.CHILD_ADULT,
            child=cls.child,
            adult=cls.other_adult,
        )

        cls.key = ConversationKey.objects.create(
            conversation=cls.conversation,
            version=1,
            wrapped_dek=b"wrapped-dek-test",
            wrap_nonce=b"012345678901",
            kek_version="test-kek-v1",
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
            guardian_relationship=self.guardian_relationship,
            aad_version=2,
            client_message_id=(
                client_message_id or uuid.uuid4()
            ),
            conversation_key=self.key,
            ciphertext=b"ciphertext-test",
            nonce=b"012345678901",
        )

    def _decision_kwargs(
        self,
        *,
        client_message_id=None,
        delivery_decision=DeliveryDecision.BLOCK,
        protection_level=ProtectionLevel.ORDINARY_SIGNAL,
        message=None,
        conversation=None,
        sender=None,
    ):
        return {
            "conversation": (
                conversation or self.conversation
            ),
            "sender": sender or self.child,
            "client_message_id": (
                client_message_id or uuid.uuid4()
            ),
            "policy_scope": PolicyScope.CHILD_TO_GUARDIAN,
            "delivery_decision": delivery_decision,
            "protection_level": protection_level,
            "policy_version": "m5-v1",
            "body_fingerprint": b"f" * 32,
            "fingerprint_key_version": "test-v1",
            "message": message,
        }

    def test_block_decision_can_exist_without_message(self):
        decision = ModerationDecision.objects.create(
            **self._decision_kwargs()
        )

        self.assertIsNone(decision.message_id)
        self.assertEqual(
            decision.delivery_decision,
            DeliveryDecision.BLOCK,
        )

    def test_allow_decision_requires_message(self):
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                ModerationDecision.objects.create(
                    **self._decision_kwargs(
                        delivery_decision=DeliveryDecision.ALLOW,
                        protection_level=ProtectionLevel.NONE,
                    )
                )

    def test_block_decision_rejects_message(self):
        client_message_id = uuid.uuid4()
        message = self._create_message(
            client_message_id=client_message_id
        )

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                ModerationDecision.objects.create(
                    **self._decision_kwargs(
                        client_message_id=client_message_id,
                        message=message,
                    )
                )

    def test_allow_decision_with_message_is_valid(self):
        client_message_id = uuid.uuid4()
        message = self._create_message(
            client_message_id=client_message_id
        )

        decision = ModerationDecision.objects.create(
            **self._decision_kwargs(
                client_message_id=client_message_id,
                delivery_decision=DeliveryDecision.ALLOW,
                protection_level=ProtectionLevel.NONE,
                message=message,
            )
        )

        self.assertEqual(
            decision.message_id,
            message.pk,
        )

    def test_allow_with_flag_requires_non_none_protection(self):
        client_message_id = uuid.uuid4()
        message = self._create_message(
            client_message_id=client_message_id
        )

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                ModerationDecision.objects.create(
                    **self._decision_kwargs(
                        client_message_id=client_message_id,
                        delivery_decision=(
                            DeliveryDecision.ALLOW_WITH_FLAG
                        ),
                        protection_level=ProtectionLevel.NONE,
                        message=message,
                    )
                )

    def test_allow_requires_none_protection(self):
        client_message_id = uuid.uuid4()
        message = self._create_message(
            client_message_id=client_message_id
        )

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                ModerationDecision.objects.create(
                    **self._decision_kwargs(
                        client_message_id=client_message_id,
                        delivery_decision=DeliveryDecision.ALLOW,
                        protection_level=(
                            ProtectionLevel.ORDINARY_SIGNAL
                        ),
                        message=message,
                    )
                )

    def test_sender_client_message_id_is_unique(self):
        client_message_id = uuid.uuid4()

        ModerationDecision.objects.create(
            **self._decision_kwargs(
                client_message_id=client_message_id
            )
        )

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                ModerationDecision.objects.create(
                    **self._decision_kwargs(
                        client_message_id=client_message_id,
                    )
                )

    def test_message_is_one_to_one(self):
        client_message_id = uuid.uuid4()
        message = self._create_message(
            client_message_id=client_message_id
        )

        ModerationDecision.objects.create(
            **self._decision_kwargs(
                client_message_id=client_message_id,
                delivery_decision=DeliveryDecision.ALLOW,
                protection_level=ProtectionLevel.NONE,
                message=message,
            )
        )

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                ModerationDecision.objects.create(
                    **self._decision_kwargs(
                        client_message_id=uuid.uuid4(),
                        delivery_decision=DeliveryDecision.ALLOW,
                        protection_level=ProtectionLevel.NONE,
                        message=message,
                    )
                )

    def test_full_clean_rejects_wrong_conversation(self):
        client_message_id = uuid.uuid4()
        message = self._create_message(
            client_message_id=client_message_id
        )

        decision = ModerationDecision(
            **self._decision_kwargs(
                client_message_id=client_message_id,
                delivery_decision=DeliveryDecision.ALLOW,
                protection_level=ProtectionLevel.NONE,
                message=message,
                conversation=self.other_conversation,
            )
        )

        with self.assertRaises(ValidationError) as raised:
            decision.full_clean(
                validate_unique=False,
                validate_constraints=False,
            )

        self.assertIn(
            "message",
            raised.exception.message_dict,
        )

    def test_full_clean_rejects_wrong_sender(self):
        client_message_id = uuid.uuid4()
        message = self._create_message(
            client_message_id=client_message_id
        )

        decision = ModerationDecision(
            **self._decision_kwargs(
                client_message_id=client_message_id,
                delivery_decision=DeliveryDecision.ALLOW,
                protection_level=ProtectionLevel.NONE,
                message=message,
                sender=self.guardian,
            )
        )

        with self.assertRaises(ValidationError) as raised:
            decision.full_clean(
                validate_unique=False,
                validate_constraints=False,
            )

        self.assertIn(
            "sender",
            raised.exception.message_dict,
        )

    def test_full_clean_rejects_wrong_client_message_id(self):
        message = self._create_message()

        decision = ModerationDecision(
            **self._decision_kwargs(
                client_message_id=uuid.uuid4(),
                delivery_decision=DeliveryDecision.ALLOW,
                protection_level=ProtectionLevel.NONE,
                message=message,
            )
        )

        with self.assertRaises(ValidationError) as raised:
            decision.full_clean(
                validate_unique=False,
                validate_constraints=False,
            )

        self.assertIn(
            "client_message_id",
            raised.exception.message_dict,
        )

    def test_full_clean_rejects_invalid_fingerprint_length(self):
        decision = ModerationDecision(
            **{
                **self._decision_kwargs(),
                "body_fingerprint": b"short",
            }
        )

        with self.assertRaises(ValidationError) as raised:
            decision.full_clean(
                validate_unique=False,
                validate_constraints=False,
            )

        self.assertIn(
            "body_fingerprint",
            raised.exception.message_dict,
        )

    def test_signal_can_be_persisted(self):
        decision = ModerationDecision.objects.create(
            **self._decision_kwargs()
        )

        signal = ModerationSignal.objects.create(
            decision=decision,
            category=ModerationCategory.PERSONAL_INFORMATION,
            rule_code="PERSONAL_ADDRESS_EXPLICIT_V1",
            delivery_effect=DeliveryDecision.BLOCK,
            protection_level=ProtectionLevel.ORDINARY_SIGNAL,
        )

        self.assertEqual(
            signal.decision_id,
            decision.pk,
        )

    def test_signal_rule_is_unique_per_decision(self):
        decision = ModerationDecision.objects.create(
            **self._decision_kwargs()
        )

        payload = {
            "decision": decision,
            "category": ModerationCategory.PERSONAL_INFORMATION,
            "rule_code": "PERSONAL_ADDRESS_EXPLICIT_V1",
            "delivery_effect": DeliveryDecision.BLOCK,
            "protection_level": ProtectionLevel.ORDINARY_SIGNAL,
        }

        ModerationSignal.objects.create(**payload)

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                ModerationSignal.objects.create(**payload)

    def test_signal_rejects_allow_effect(self):
        decision = ModerationDecision.objects.create(
            **self._decision_kwargs()
        )

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                ModerationSignal.objects.create(
                    decision=decision,
                    category=ModerationCategory.VERBAL_AGGRESSION,
                    rule_code="VERBAL_TEST_V1",
                    delivery_effect=DeliveryDecision.ALLOW,
                    protection_level=(
                        ProtectionLevel.ORDINARY_SIGNAL
                    ),
                )

    def test_signal_rejects_none_protection(self):
        decision = ModerationDecision.objects.create(
            **self._decision_kwargs()
        )

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                ModerationSignal.objects.create(
                    decision=decision,
                    category=ModerationCategory.VERBAL_AGGRESSION,
                    rule_code="VERBAL_TEST_V1",
                    delivery_effect=(
                        DeliveryDecision.ALLOW_WITH_FLAG
                    ),
                    protection_level=ProtectionLevel.NONE,
                )
