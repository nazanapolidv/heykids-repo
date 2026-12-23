import uuid

from django.test import TestCase

from modules.accounts.models import User
from modules.contacts.models import ContactPair
from modules.messaging.models import Conversation, ConversationType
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
from modules.risk.enums import (
    RiskCorrelationFamily,
    RiskPerspectiveRole,
)
from modules.risk.exceptions import (
    RiskPolicyCompatibilityError,
    RiskStateError,
    RiskValidationError,
)
from modules.risk.normalization import (
    SUPPORTED_RULE_CODES,
    normalize_moderation_signal,
)


class RiskNormalizationTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.guardian = User.objects.create_adult(
            email="m6.norm.guardian@example.com",
            alias="m6.norm.guardian",
            password="SecurePassword123!",
        )
        cls.authorized_adult = User.objects.create_adult(
            email="m6.norm.authorized@example.com",
            alias="m6.norm.authorized",
            password="SecurePassword123!",
        )

        child_one = User.objects.create_child(
            alias="m6.norm.child.one",
        )
        child_two = User.objects.create_child(
            alias="m6.norm.child.two",
        )

        ordered = sorted(
            (child_one, child_two),
            key=lambda user: user.id.int,
        )

        cls.child_a = ordered[0]
        cls.child_b = ordered[1]

        cls.pair = ContactPair.objects.create(
            child_a=cls.child_a,
            child_b=cls.child_b,
        )

        cls.child_child_conversation = Conversation.objects.create(
            conversation_type=ConversationType.CHILD_CHILD,
            pair=cls.pair,
        )

        cls.guardian_conversation = Conversation.objects.create(
            conversation_type=ConversationType.CHILD_ADULT,
            child=cls.child_a,
            adult=cls.guardian,
        )

        cls.authorized_conversation = Conversation.objects.create(
            conversation_type=ConversationType.CHILD_ADULT,
            child=cls.child_a,
            adult=cls.authorized_adult,
        )

    def _create_decision(
        self,
        *,
        scope,
        conversation,
        sender,
        protection_level=ProtectionLevel.ORDINARY_SIGNAL,
    ):
        return ModerationDecision.objects.create(
            conversation=conversation,
            sender=sender,
            client_message_id=uuid.uuid4(),
            policy_scope=scope,
            delivery_decision=DeliveryDecision.BLOCK,
            protection_level=protection_level,
            policy_version="m5-v1",
            body_fingerprint=b"n" * 32,
            fingerprint_key_version="test-v1",
            message=None,
        )

    def _create_signal(
        self,
        *,
        rule_code,
        scope,
        conversation,
        sender,
        category,
        delivery_effect,
        protection_level,
    ):
        decision = self._create_decision(
            scope=scope,
            conversation=conversation,
            sender=sender,
            protection_level=protection_level,
        )

        return ModerationSignal.objects.create(
            decision=decision,
            category=category,
            rule_code=rule_code,
            delivery_effect=delivery_effect,
            protection_level=protection_level,
        )

    def _ordinary_signal(
        self,
        *,
        rule_code="THREAT_DIRECT_PHYSICAL_V1",
        scope=PolicyScope.CHILD_TO_CHILD,
        conversation=None,
        sender=None,
        category=ModerationCategory.THREATS_AND_INTIMIDATION,
    ):
        return self._create_signal(
            rule_code=rule_code,
            scope=scope,
            conversation=(
                conversation or self.child_child_conversation
            ),
            sender=sender or self.child_a,
            category=category,
            delivery_effect=DeliveryDecision.BLOCK,
            protection_level=ProtectionLevel.ORDINARY_SIGNAL,
        )

    def _priority_signal(
        self,
        *,
        rule_code,
        scope=PolicyScope.CHILD_TO_CHILD,
        conversation=None,
        sender=None,
        category=ModerationCategory.CHILD_VULNERABILITY,
    ):
        return self._create_signal(
            rule_code=rule_code,
            scope=scope,
            conversation=(
                conversation or self.child_child_conversation
            ),
            sender=sender or self.child_a,
            category=category,
            delivery_effect=DeliveryDecision.ALLOW_WITH_FLAG,
            protection_level=ProtectionLevel.PRIORITY_SIGNAL,
        )

    def test_supported_rule_codes_are_exactly_m5_v1_contract(self):
        self.assertEqual(
            SUPPORTED_RULE_CODES,
            frozenset(
                {
                    "VULNERABILITY_THREAT_RECEIVED_V1",
                    "SEXUAL_REQUEST_RECEIVED_V1",
                    "VULNERABILITY_SELF_HARM_V1",
                    "THREAT_DIRECT_KILL_V1",
                    "THREAT_DIRECT_PHYSICAL_V1",
                    "SEXUAL_IMAGE_REQUEST_V1",
                    "PERSONAL_EMAIL_EXPLICIT_V1",
                    "PERSONAL_PHONE_EXPLICIT_V1",
                    "PERSONAL_ADDRESS_EXPLICIT_V1",
                    "PERSONAL_REQUEST_EXPLICIT_V1",
                    "VERBAL_AGGRESSION_LEXICON_V1",
                }
            ),
        )

    def test_every_supported_rule_normalizes_to_expected_family(self):
        cases = (
            (
                "VERBAL_AGGRESSION_LEXICON_V1",
                ModerationCategory.VERBAL_AGGRESSION,
                DeliveryDecision.ALLOW_WITH_FLAG,
                ProtectionLevel.ORDINARY_SIGNAL,
                RiskCorrelationFamily.VERBAL_AGGRESSION,
                PolicyScope.CHILD_TO_CHILD,
                self.child_child_conversation,
                self.child_a,
            ),
            (
                "VULNERABILITY_THREAT_RECEIVED_V1",
                ModerationCategory.CHILD_VULNERABILITY,
                DeliveryDecision.ALLOW_WITH_FLAG,
                ProtectionLevel.PRIORITY_SIGNAL,
                RiskCorrelationFamily.CHILD_VULNERABILITY,
                PolicyScope.CHILD_TO_CHILD,
                self.child_child_conversation,
                self.child_a,
            ),
            (
                "SEXUAL_REQUEST_RECEIVED_V1",
                ModerationCategory.SEXUAL_CONTENT,
                DeliveryDecision.ALLOW_WITH_FLAG,
                ProtectionLevel.PRIORITY_SIGNAL,
                RiskCorrelationFamily.SEXUAL_REQUEST,
                PolicyScope.CHILD_TO_CHILD,
                self.child_child_conversation,
                self.child_a,
            ),
            (
                "VULNERABILITY_SELF_HARM_V1",
                ModerationCategory.CHILD_VULNERABILITY,
                DeliveryDecision.ALLOW_WITH_FLAG,
                ProtectionLevel.PRIORITY_SIGNAL,
                RiskCorrelationFamily.CHILD_VULNERABILITY,
                PolicyScope.CHILD_TO_CHILD,
                self.child_child_conversation,
                self.child_a,
            ),
            (
                "THREAT_DIRECT_KILL_V1",
                ModerationCategory.THREATS_AND_INTIMIDATION,
                DeliveryDecision.BLOCK,
                ProtectionLevel.ORDINARY_SIGNAL,
                RiskCorrelationFamily.DIRECT_THREAT,
                PolicyScope.CHILD_TO_CHILD,
                self.child_child_conversation,
                self.child_a,
            ),
            (
                "THREAT_DIRECT_PHYSICAL_V1",
                ModerationCategory.THREATS_AND_INTIMIDATION,
                DeliveryDecision.BLOCK,
                ProtectionLevel.ORDINARY_SIGNAL,
                RiskCorrelationFamily.DIRECT_THREAT,
                PolicyScope.CHILD_TO_CHILD,
                self.child_child_conversation,
                self.child_a,
            ),
            (
                "SEXUAL_IMAGE_REQUEST_V1",
                ModerationCategory.SEXUAL_CONTENT,
                DeliveryDecision.BLOCK,
                ProtectionLevel.ORDINARY_SIGNAL,
                RiskCorrelationFamily.SEXUAL_REQUEST,
                PolicyScope.CHILD_TO_CHILD,
                self.child_child_conversation,
                self.child_a,
            ),
            (
                "PERSONAL_EMAIL_EXPLICIT_V1",
                ModerationCategory.PERSONAL_INFORMATION,
                DeliveryDecision.BLOCK,
                ProtectionLevel.ORDINARY_SIGNAL,
                RiskCorrelationFamily.PERSONAL_INFORMATION,
                PolicyScope.CHILD_TO_CHILD,
                self.child_child_conversation,
                self.child_a,
            ),
            (
                "PERSONAL_PHONE_EXPLICIT_V1",
                ModerationCategory.PERSONAL_INFORMATION,
                DeliveryDecision.BLOCK,
                ProtectionLevel.ORDINARY_SIGNAL,
                RiskCorrelationFamily.PERSONAL_INFORMATION,
                PolicyScope.CHILD_TO_CHILD,
                self.child_child_conversation,
                self.child_a,
            ),
            (
                "PERSONAL_ADDRESS_EXPLICIT_V1",
                ModerationCategory.PERSONAL_INFORMATION,
                DeliveryDecision.BLOCK,
                ProtectionLevel.ORDINARY_SIGNAL,
                RiskCorrelationFamily.PERSONAL_INFORMATION,
                PolicyScope.CHILD_TO_CHILD,
                self.child_child_conversation,
                self.child_a,
            ),
            (
                "PERSONAL_REQUEST_EXPLICIT_V1",
                ModerationCategory.PERSONAL_INFORMATION,
                DeliveryDecision.BLOCK,
                ProtectionLevel.ORDINARY_SIGNAL,
                RiskCorrelationFamily.PERSONAL_INFORMATION,
                PolicyScope.AUTHORIZED_ADULT_TO_CHILD,
                self.authorized_conversation,
                self.authorized_adult,
            ),
        )

        for (
            rule_code,
            category,
            delivery_effect,
            protection_level,
            family,
            scope,
            conversation,
            sender,
        ) in cases:
            with self.subTest(rule_code=rule_code):
                signal = self._create_signal(
                    rule_code=rule_code,
                    scope=scope,
                    conversation=conversation,
                    sender=sender,
                    category=category,
                    delivery_effect=delivery_effect,
                    protection_level=protection_level,
                )

                perspectives = normalize_moderation_signal(signal)

                self.assertGreaterEqual(len(perspectives), 1)
                self.assertTrue(
                    all(
                        perspective.correlation_family == family
                        for perspective in perspectives
                    )
                )
                self.assertTrue(
                    all(
                        perspective.rule_code == rule_code
                        for perspective in perspectives
                    )
                )

    def test_self_reported_rules_create_child_perspective(self):
        cases = (
            (
                "VULNERABILITY_THREAT_RECEIVED_V1",
                ModerationCategory.CHILD_VULNERABILITY,
            ),
            (
                "SEXUAL_REQUEST_RECEIVED_V1",
                ModerationCategory.SEXUAL_CONTENT,
            ),
            (
                "VULNERABILITY_SELF_HARM_V1",
                ModerationCategory.CHILD_VULNERABILITY,
            ),
        )

        for rule_code, category in cases:
            with self.subTest(rule_code=rule_code):
                signal = self._priority_signal(
                    rule_code=rule_code,
                    category=category,
                )

                perspectives = normalize_moderation_signal(signal)

                self.assertEqual(len(perspectives), 1)

                perspective = perspectives[0]

                self.assertEqual(
                    perspective.subject_child_id,
                    self.child_a.id,
                )
                self.assertEqual(
                    perspective.message_sender_id,
                    self.child_a.id,
                )
                self.assertEqual(
                    perspective.counterparty_id,
                    self.child_b.id,
                )
                self.assertEqual(
                    perspective.perspective_role,
                    RiskPerspectiveRole.SELF_REPORTED,
                )

    def test_self_reported_supports_all_child_sender_scopes(self):
        cases = (
            (
                PolicyScope.CHILD_TO_CHILD,
                self.child_child_conversation,
                self.child_a,
                self.child_b,
            ),
            (
                PolicyScope.CHILD_TO_GUARDIAN,
                self.guardian_conversation,
                self.child_a,
                self.guardian,
            ),
            (
                PolicyScope.CHILD_TO_AUTHORIZED_ADULT,
                self.authorized_conversation,
                self.child_a,
                self.authorized_adult,
            ),
        )

        for scope, conversation, sender, counterparty in cases:
            with self.subTest(scope=scope):
                signal = self._priority_signal(
                    rule_code="VULNERABILITY_SELF_HARM_V1",
                    scope=scope,
                    conversation=conversation,
                    sender=sender,
                )

                perspective = normalize_moderation_signal(signal)[0]

                self.assertEqual(
                    perspective.subject_child_id,
                    self.child_a.id,
                )
                self.assertEqual(
                    perspective.counterparty_id,
                    counterparty.id,
                )
                self.assertEqual(
                    perspective.perspective_role,
                    RiskPerspectiveRole.SELF_REPORTED,
                )

    def test_direct_child_child_creates_actor_and_target(self):
        signal = self._ordinary_signal()

        perspectives = normalize_moderation_signal(signal)

        self.assertEqual(len(perspectives), 2)

        by_role = {
            perspective.perspective_role: perspective
            for perspective in perspectives
        }

        actor = by_role[RiskPerspectiveRole.ACTOR]
        target = by_role[RiskPerspectiveRole.TARGET]

        self.assertEqual(actor.subject_child_id, self.child_a.id)
        self.assertEqual(actor.message_sender_id, self.child_a.id)
        self.assertEqual(actor.counterparty_id, self.child_b.id)

        self.assertEqual(target.subject_child_id, self.child_b.id)
        self.assertEqual(target.message_sender_id, self.child_a.id)
        self.assertEqual(target.counterparty_id, self.child_a.id)

    def test_direct_rules_support_all_five_scopes(self):
        cases = (
            (
                PolicyScope.CHILD_TO_CHILD,
                self.child_child_conversation,
                self.child_a,
                {
                    RiskPerspectiveRole.ACTOR,
                    RiskPerspectiveRole.TARGET,
                },
            ),
            (
                PolicyScope.CHILD_TO_GUARDIAN,
                self.guardian_conversation,
                self.child_a,
                {RiskPerspectiveRole.ACTOR},
            ),
            (
                PolicyScope.GUARDIAN_TO_CHILD,
                self.guardian_conversation,
                self.guardian,
                {RiskPerspectiveRole.TARGET},
            ),
            (
                PolicyScope.CHILD_TO_AUTHORIZED_ADULT,
                self.authorized_conversation,
                self.child_a,
                {RiskPerspectiveRole.ACTOR},
            ),
            (
                PolicyScope.AUTHORIZED_ADULT_TO_CHILD,
                self.authorized_conversation,
                self.authorized_adult,
                {RiskPerspectiveRole.TARGET},
            ),
        )

        for scope, conversation, sender, expected_roles in cases:
            with self.subTest(scope=scope):
                signal = self._ordinary_signal(
                    scope=scope,
                    conversation=conversation,
                    sender=sender,
                )

                perspectives = normalize_moderation_signal(signal)

                self.assertEqual(
                    {
                        perspective.perspective_role
                        for perspective in perspectives
                    },
                    expected_roles,
                )

                self.assertTrue(
                    all(
                        perspective.correlation_family
                        == RiskCorrelationFamily.DIRECT_THREAT
                        for perspective in perspectives
                    )
                )

    def test_personal_information_child_child_creates_two_involved(self):
        signal = self._ordinary_signal(
            rule_code="PERSONAL_EMAIL_EXPLICIT_V1",
            category=ModerationCategory.PERSONAL_INFORMATION,
        )

        perspectives = normalize_moderation_signal(signal)

        self.assertEqual(len(perspectives), 2)

        self.assertEqual(
            {
                perspective.subject_child_id
                for perspective in perspectives
            },
            {
                self.child_a.id,
                self.child_b.id,
            },
        )

        self.assertTrue(
            all(
                perspective.perspective_role
                == RiskPerspectiveRole.INVOLVED
                for perspective in perspectives
            )
        )

    def test_personal_information_supports_all_allowed_scopes(self):
        scopes = (
            (
                PolicyScope.CHILD_TO_CHILD,
                self.child_child_conversation,
                self.child_a,
                2,
            ),
            (
                PolicyScope.CHILD_TO_AUTHORIZED_ADULT,
                self.authorized_conversation,
                self.child_a,
                1,
            ),
            (
                PolicyScope.AUTHORIZED_ADULT_TO_CHILD,
                self.authorized_conversation,
                self.authorized_adult,
                1,
            ),
        )

        rule_codes = (
            "PERSONAL_EMAIL_EXPLICIT_V1",
            "PERSONAL_PHONE_EXPLICIT_V1",
            "PERSONAL_ADDRESS_EXPLICIT_V1",
        )

        for rule_code in rule_codes:
            for scope, conversation, sender, expected_count in scopes:
                with self.subTest(
                    rule_code=rule_code,
                    scope=scope,
                ):
                    signal = self._ordinary_signal(
                        rule_code=rule_code,
                        scope=scope,
                        conversation=conversation,
                        sender=sender,
                        category=(
                            ModerationCategory.PERSONAL_INFORMATION
                        ),
                    )

                    perspectives = normalize_moderation_signal(
                        signal
                    )

                    self.assertEqual(
                        len(perspectives),
                        expected_count,
                    )
                    self.assertTrue(
                        all(
                            perspective.perspective_role
                            == RiskPerspectiveRole.INVOLVED
                            for perspective in perspectives
                        )
                    )

    def test_personal_request_is_target_for_authorized_adult_to_child(self):
        signal = self._ordinary_signal(
            rule_code="PERSONAL_REQUEST_EXPLICIT_V1",
            scope=PolicyScope.AUTHORIZED_ADULT_TO_CHILD,
            conversation=self.authorized_conversation,
            sender=self.authorized_adult,
            category=ModerationCategory.PERSONAL_INFORMATION,
        )

        perspectives = normalize_moderation_signal(signal)

        self.assertEqual(len(perspectives), 1)

        perspective = perspectives[0]

        self.assertEqual(
            perspective.subject_child_id,
            self.child_a.id,
        )
        self.assertEqual(
            perspective.message_sender_id,
            self.authorized_adult.id,
        )
        self.assertEqual(
            perspective.counterparty_id,
            self.authorized_adult.id,
        )
        self.assertEqual(
            perspective.perspective_role,
            RiskPerspectiveRole.TARGET,
        )

    def test_unknown_rule_is_rejected(self):
        signal = self._ordinary_signal(
            rule_code="UNKNOWN_RULE_V1",
        )

        with self.assertRaises(RiskPolicyCompatibilityError):
            normalize_moderation_signal(signal)

    def test_incompatible_scope_and_rule_are_rejected(self):
        signal = self._ordinary_signal(
            rule_code="PERSONAL_EMAIL_EXPLICIT_V1",
            scope=PolicyScope.CHILD_TO_GUARDIAN,
            conversation=self.guardian_conversation,
            sender=self.child_a,
            category=ModerationCategory.PERSONAL_INFORMATION,
        )

        with self.assertRaises(RiskPolicyCompatibilityError):
            normalize_moderation_signal(signal)

    def test_rule_metadata_mismatch_is_rejected(self):
        signal = self._ordinary_signal(
            rule_code="THREAT_DIRECT_KILL_V1",
            category=ModerationCategory.PERSONAL_INFORMATION,
        )

        with self.assertRaises(RiskPolicyCompatibilityError):
            normalize_moderation_signal(signal)

    def test_scope_conversation_shape_mismatch_is_rejected(self):
        signal = self._ordinary_signal(
            scope=PolicyScope.CHILD_TO_GUARDIAN,
            conversation=self.child_child_conversation,
            sender=self.child_a,
        )

        with self.assertRaises(RiskStateError):
            normalize_moderation_signal(signal)

    def test_sender_direction_mismatch_is_rejected(self):
        signal = self._ordinary_signal(
            scope=PolicyScope.GUARDIAN_TO_CHILD,
            conversation=self.guardian_conversation,
            sender=self.child_a,
        )

        with self.assertRaises(RiskStateError):
            normalize_moderation_signal(signal)

    def test_unpersisted_signal_is_rejected(self):
        signal = ModerationSignal(
            category=ModerationCategory.THREATS_AND_INTIMIDATION,
            rule_code="THREAT_DIRECT_PHYSICAL_V1",
            delivery_effect=DeliveryDecision.BLOCK,
            protection_level=ProtectionLevel.ORDINARY_SIGNAL,
        )

        with self.assertRaises(RiskValidationError):
            normalize_moderation_signal(signal)

    def test_output_order_is_deterministic(self):
        signal = self._ordinary_signal(
            rule_code="PERSONAL_EMAIL_EXPLICIT_V1",
            category=ModerationCategory.PERSONAL_INFORMATION,
        )

        first = normalize_moderation_signal(signal)
        second = normalize_moderation_signal(signal)

        self.assertEqual(first, second)

        ordered_subject_ids = tuple(
            perspective.subject_child_id.int
            for perspective in first
        )

        self.assertEqual(
            ordered_subject_ids,
            tuple(sorted(ordered_subject_ids)),
        )

    def test_occurred_at_uses_decision_created_at(self):
        signal = self._ordinary_signal()

        perspectives = normalize_moderation_signal(signal)

        self.assertTrue(
            all(
                perspective.occurred_at
                == signal.decision.created_at
                for perspective in perspectives
            )
        )
