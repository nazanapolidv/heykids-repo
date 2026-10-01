import uuid
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

from django.db import (
    close_old_connections,
    connections,
)
from django.test import TransactionTestCase

from modules.accounts.models import User
from modules.contacts.models import ContactPair
from modules.messaging.models import (
    Conversation,
    ConversationType,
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
from modules.risk.locking import risk_transaction
from modules.risk.models import (
    RiskAssessment,
    RiskAssessmentEvidence,
    RiskEvidence,
)
from modules.risk.policy import (
    DIRECT_PHYSICAL_REPEAT_24H,
)
from modules.risk.services import (
    process_moderation_decision,
)


class RiskConcurrencyTests(TransactionTestCase):
    reset_sequences = False

    def setUp(self):
        child_one = User.objects.create_child(
            alias=f"m6.conc.child.one.{uuid.uuid4().hex[:8]}",
        )
        child_two = User.objects.create_child(
            alias=f"m6.conc.child.two.{uuid.uuid4().hex[:8]}",
        )

        ordered = sorted(
            (child_one, child_two),
            key=lambda user: user.id.int,
        )

        self.child_a = ordered[0]
        self.child_b = ordered[1]

        self.guardian = User.objects.create_adult(
            email=(
                f"m6.conc.{uuid.uuid4().hex[:8]}"
                "@example.com"
            ),
            alias=f"m6.conc.guardian.{uuid.uuid4().hex[:8]}",
            password="SecurePassword123!",
        )

        self.pair = ContactPair.objects.create(
            child_a=self.child_a,
            child_b=self.child_b,
        )

        self.child_child_conversation = (
            Conversation.objects.create(
                conversation_type=(
                    ConversationType.CHILD_CHILD
                ),
                pair=self.pair,
            )
        )

        self.child_adult_conversation = (
            Conversation.objects.create(
                conversation_type=(
                    ConversationType.CHILD_ADULT
                ),
                child=self.child_a,
                adult=self.guardian,
            )
        )

    def _physical_decision(
        self,
        *,
        conversation,
        sender,
        scope,
    ):
        decision = ModerationDecision.objects.create(
            conversation=conversation,
            sender=sender,
            client_message_id=uuid.uuid4(),
            policy_scope=scope,
            delivery_decision=DeliveryDecision.BLOCK,
            protection_level=(
                ProtectionLevel.ORDINARY_SIGNAL
            ),
            policy_version="m5-v1",
            body_fingerprint=b"c" * 32,
            fingerprint_key_version="test-v1",
            message=None,
        )

        ModerationSignal.objects.create(
            decision=decision,
            category=(
                ModerationCategory.THREATS_AND_INTIMIDATION
            ),
            rule_code="THREAT_DIRECT_PHYSICAL_V1",
            delivery_effect=DeliveryDecision.BLOCK,
            protection_level=(
                ProtectionLevel.ORDINARY_SIGNAL
            ),
        )

        return decision

    def _process_worker(
        self,
        *,
        decision_id,
        barrier,
    ):
        close_old_connections()

        try:
            barrier.wait(timeout=10)

            result = process_moderation_decision(
                decision_id
            )

            return (
                result.created,
                tuple(
                    assessment.id
                    for assessment in result.assessments
                ),
            )

        finally:
            connections.close_all()

    def test_two_workers_same_decision_converge_without_duplicates(
        self,
    ):
        decision = self._physical_decision(
            conversation=self.child_child_conversation,
            sender=self.child_a,
            scope=PolicyScope.CHILD_TO_CHILD,
        )

        barrier = Barrier(2)

        with ThreadPoolExecutor(
            max_workers=2
        ) as executor:
            futures = [
                executor.submit(
                    self._process_worker,
                    decision_id=decision.id,
                    barrier=barrier,
                )
                for _ in range(2)
            ]

            results = [
                future.result(timeout=20)
                for future in futures
            ]

        self.assertEqual(
            sorted(
                created
                for created, _ in results
            ),
            [False, True],
        )

        assessment_id_sets = {
            assessment_ids
            for _, assessment_ids in results
        }

        self.assertEqual(
            len(assessment_id_sets),
            1,
        )

        self.assertEqual(
            RiskEvidence.objects.count(),
            2,
        )
        self.assertEqual(
            RiskAssessment.objects.count(),
            2,
        )
        self.assertEqual(
            RiskAssessmentEvidence.objects.count(),
            2,
        )

    def test_two_decisions_same_child_serialize_without_duplicates(
        self,
    ):
        first = self._physical_decision(
            conversation=self.child_adult_conversation,
            sender=self.child_a,
            scope=PolicyScope.CHILD_TO_GUARDIAN,
        )

        second = self._physical_decision(
            conversation=self.child_adult_conversation,
            sender=self.child_a,
            scope=PolicyScope.CHILD_TO_GUARDIAN,
        )

        barrier = Barrier(2)

        with ThreadPoolExecutor(
            max_workers=2
        ) as executor:
            first_future = executor.submit(
                self._process_worker,
                decision_id=first.id,
                barrier=barrier,
            )
            second_future = executor.submit(
                self._process_worker,
                decision_id=second.id,
                barrier=barrier,
            )

            first_result = first_future.result(
                timeout=20
            )
            second_result = second_future.result(
                timeout=20
            )

        self.assertTrue(first_result[0])
        self.assertTrue(second_result[0])

        self.assertEqual(
            RiskEvidence.objects.count(),
            2,
        )

        self.assertEqual(
            RiskAssessment.objects.count(),
            2,
        )

        self.assertEqual(
            RiskAssessmentEvidence.objects.count(),
            4,
        )

        assessments = tuple(
            RiskAssessment.objects.order_by(
                "trigger_decision_id"
            )
        )

        self.assertEqual(
            {
                assessment.assessment_rule_code
                for assessment in assessments
            },
            {
                DIRECT_PHYSICAL_REPEAT_24H,
            },
        )

    def _inverse_lock_worker(
        self,
        *,
        subject_ids,
        barrier,
    ):
        close_old_connections()

        try:
            barrier.wait(timeout=10)

            with risk_transaction(subject_ids):
                return True

        finally:
            connections.close_all()

    def test_inverse_child_order_does_not_deadlock(self):
        forward = (
            self.child_a.id,
            self.child_b.id,
        )
        reverse = (
            self.child_b.id,
            self.child_a.id,
        )

        barrier = Barrier(2)

        with ThreadPoolExecutor(
            max_workers=2
        ) as executor:
            first = executor.submit(
                self._inverse_lock_worker,
                subject_ids=forward,
                barrier=barrier,
            )
            second = executor.submit(
                self._inverse_lock_worker,
                subject_ids=reverse,
                barrier=barrier,
            )

            self.assertTrue(
                first.result(timeout=20)
            )
            self.assertTrue(
                second.result(timeout=20)
            )
