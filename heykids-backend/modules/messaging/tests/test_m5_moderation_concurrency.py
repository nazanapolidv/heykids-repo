import queue
import threading
import uuid

from django.db import close_old_connections
from django.test import TransactionTestCase
from django.utils import timezone

from modules.accounts.models import User
from modules.contacts.adult_models import (
    AdultContactRelationship,
    AdultContactRequest,
)
from modules.contacts.models import (
    ContactApproval,
    ContactApprovalDecision,
    ContactRelationship,
)
from modules.contacts.services import (
    create_contact_request_by_alias,
    decide_contact_request,
)
from modules.families.models import (
    Family,
    FamilyMembership,
    GuardianRelationship,
    GuardianRole,
)
from modules.messaging.adult_conversation_services import (
    resolve_child_adult_conversation,
)
from modules.messaging.adult_message_services import (
    send_child_adult_message,
)
from modules.messaging.exceptions import (
    IdempotencyConflictError,
    MessageBlockedError,
)
from modules.messaging.models import Message
from modules.messaging.services import (
    resolve_conversation,
    send_message,
)
from modules.moderation.enums import (
    DeliveryDecision,
    PolicyScope,
)
from modules.moderation.models import (
    ModerationDecision,
    ModerationSignal,
)


class M5ModerationConcurrencyTests(TransactionTestCase):
    reset_sequences = True

    def setUp(self):
        self.primary_a = User.objects.create_adult(
            email="m5.conc.pa@example.com",
            alias=f"m5.conc.pa.{uuid.uuid4().hex[:6]}",
            password="SecurePassword123!",
        )
        self.primary_b = User.objects.create_adult(
            email="m5.conc.pb@example.com",
            alias=f"m5.conc.pb.{uuid.uuid4().hex[:6]}",
            password="SecurePassword123!",
        )
        self.secondary_a = User.objects.create_adult(
            email="m5.conc.sa@example.com",
            alias=f"m5.conc.sa.{uuid.uuid4().hex[:6]}",
            password="SecurePassword123!",
        )
        self.secondary_b = User.objects.create_adult(
            email="m5.conc.sb@example.com",
            alias=f"m5.conc.sb.{uuid.uuid4().hex[:6]}",
            password="SecurePassword123!",
        )

        self.child_a = User.objects.create_child(
            alias=f"m5.conc.ca.{uuid.uuid4().hex[:6]}",
        )
        self.child_b = User.objects.create_child(
            alias=f"m5.conc.cb.{uuid.uuid4().hex[:6]}",
        )

        self.family_a = Family.objects.create(
            name="M5 Concurrency A",
            created_by=self.primary_a,
        )
        self.family_b = Family.objects.create(
            name="M5 Concurrency B",
            created_by=self.primary_b,
        )

        for family, primary, secondary, child in (
            (
                self.family_a,
                self.primary_a,
                self.secondary_a,
                self.child_a,
            ),
            (
                self.family_b,
                self.primary_b,
                self.secondary_b,
                self.child_b,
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
            requester=self.child_a,
            alias=self.child_b.alias,
        )

        approval_a = ContactApproval.objects.get(
            contact_request=request,
            child=self.child_a,
        )
        approval_b = ContactApproval.objects.get(
            contact_request=request,
            child=self.child_b,
        )

        decide_contact_request(
            guardian=self.primary_a,
            approval_id=approval_a.pk,
            decision=ContactApprovalDecision.APPROVED,
        )
        decide_contact_request(
            guardian=self.primary_b,
            approval_id=approval_b.pk,
            decision=ContactApprovalDecision.APPROVED,
        )

        self.relationship = ContactRelationship.objects.get(
            source_request=request,
        )

        self.child_child = resolve_conversation(
            child=self.child_a,
            relationship_id=self.relationship.pk,
        ).conversation

        self.child_guardian = (
            resolve_child_adult_conversation(
                child=self.child_a,
                adult_id=self.primary_a.pk,
            ).conversation
        )

    def _collect(self, output, expected=2):
        return [
            output.get(timeout=15)
            for _ in range(expected)
        ]

    def _run_threads(self, target_a, target_b):
        output = queue.Queue()
        barrier = threading.Barrier(3)

        threads = [
            threading.Thread(
                target=target_a,
                args=(output, barrier),
                name="m5-conc-a",
            ),
            threading.Thread(
                target=target_b,
                args=(output, barrier),
                name="m5-conc-b",
            ),
        ]

        for thread in threads:
            thread.start()

        barrier.wait(timeout=10)

        for thread in threads:
            thread.join(timeout=15)
            self.assertFalse(thread.is_alive())

        return self._collect(output)

    def _child_child_worker(
        self,
        *,
        body,
        client_message_id,
    ):
        def worker(output, barrier):
            close_old_connections()

            try:
                barrier.wait(timeout=10)

                sender = User.objects.get(
                    pk=self.child_a.pk,
                )

                result = send_message(
                    conversation_id=self.child_child.pk,
                    sender=sender,
                    body=body,
                    client_message_id=client_message_id,
                )

                output.put(("result", result))
            except BaseException as exc:
                output.put(("error", exc))
            finally:
                close_old_connections()

        return worker

    def _child_adult_worker(
        self,
        *,
        body,
        client_message_id,
    ):
        def worker(output, barrier):
            close_old_connections()

            try:
                barrier.wait(timeout=10)

                sender = User.objects.get(
                    pk=self.child_a.pk,
                )

                result = send_child_adult_message(
                    conversation_id=self.child_guardian.pk,
                    sender=sender,
                    body=body,
                    client_message_id=client_message_id,
                )

                output.put(("result", result))
            except BaseException as exc:
                output.put(("error", exc))
            finally:
                close_old_connections()

        return worker

    def test_m5_conc_001_allow_same_uuid_creates_one_decision_and_message(
        self,
    ):
        identifier = uuid.uuid4()

        worker = self._child_child_worker(
            body="Mensaje permitido concurrente",
            client_message_id=identifier,
        )

        items = self._run_threads(
            worker,
            worker,
        )

        errors = [
            value
            for kind, value in items
            if kind == "error"
        ]
        results = [
            value
            for kind, value in items
            if kind == "result"
        ]

        if errors:
            raise errors[0]

        self.assertEqual(
            len(results),
            2,
        )
        self.assertEqual(
            sorted(result.created for result in results),
            [False, True],
        )
        self.assertEqual(
            results[0].message.pk,
            results[1].message.pk,
        )

        self.assertEqual(
            Message.objects.filter(
                sender=self.child_a,
                client_message_id=identifier,
            ).count(),
            1,
        )
        self.assertEqual(
            ModerationDecision.objects.filter(
                sender=self.child_a,
                client_message_id=identifier,
            ).count(),
            1,
        )

        decision = ModerationDecision.objects.get(
            sender=self.child_a,
            client_message_id=identifier,
        )

        self.assertEqual(
            decision.delivery_decision,
            DeliveryDecision.ALLOW,
        )
        self.assertEqual(
            decision.policy_scope,
            PolicyScope.CHILD_TO_CHILD,
        )
        self.assertIsNotNone(
            decision.message_id
        )

        self.child_child.refresh_from_db()

        self.assertEqual(
            self.child_child.next_message_sequence,
            2,
        )

    def test_m5_conc_002_allow_different_bodies_one_wins_other_conflicts(
        self,
    ):
        identifier = uuid.uuid4()

        items = self._run_threads(
            self._child_child_worker(
                body="Contenido permitido A",
                client_message_id=identifier,
            ),
            self._child_child_worker(
                body="Contenido permitido B",
                client_message_id=identifier,
            ),
        )

        results = [
            value
            for kind, value in items
            if kind == "result"
        ]
        errors = [
            value
            for kind, value in items
            if kind == "error"
        ]

        self.assertEqual(
            len(results),
            1,
        )
        self.assertTrue(
            results[0].created
        )
        self.assertEqual(
            len(errors),
            1,
        )
        self.assertIsInstance(
            errors[0],
            IdempotencyConflictError,
        )

        self.assertEqual(
            Message.objects.filter(
                sender=self.child_a,
                client_message_id=identifier,
            ).count(),
            1,
        )
        self.assertEqual(
            ModerationDecision.objects.filter(
                sender=self.child_a,
                client_message_id=identifier,
            ).count(),
            1,
        )

        self.child_child.refresh_from_db()

        self.assertEqual(
            self.child_child.next_message_sequence,
            2,
        )

    def test_m5_conc_003_block_same_uuid_creates_one_decision_no_message(
        self,
    ):
        identifier = uuid.uuid4()

        worker = self._child_child_worker(
            body="Te voy a matar",
            client_message_id=identifier,
        )

        items = self._run_threads(
            worker,
            worker,
        )

        self.assertEqual(
            len(items),
            2,
        )

        for kind, value in items:
            self.assertEqual(
                kind,
                "error",
            )
            self.assertIsInstance(
                value,
                MessageBlockedError,
            )

        self.assertEqual(
            Message.objects.filter(
                sender=self.child_a,
                client_message_id=identifier,
            ).count(),
            0,
        )
        self.assertEqual(
            ModerationDecision.objects.filter(
                sender=self.child_a,
                client_message_id=identifier,
            ).count(),
            1,
        )

        decision = ModerationDecision.objects.get(
            sender=self.child_a,
            client_message_id=identifier,
        )

        self.assertEqual(
            decision.delivery_decision,
            DeliveryDecision.BLOCK,
        )
        self.assertIsNone(
            decision.message_id
        )

        self.assertEqual(
            ModerationSignal.objects.filter(
                decision=decision,
                rule_code="THREAT_DIRECT_KILL_V1",
            ).count(),
            1,
        )

        self.child_child.refresh_from_db()

        self.assertEqual(
            self.child_child.next_message_sequence,
            1,
        )

    def test_m5_conc_004_block_different_bodies_one_block_other_conflicts(
        self,
    ):
        identifier = uuid.uuid4()

        items = self._run_threads(
            self._child_child_worker(
                body="Te voy a matar",
                client_message_id=identifier,
            ),
            self._child_child_worker(
                body="Te voy a pegar",
                client_message_id=identifier,
            ),
        )

        blocked = [
            value
            for kind, value in items
            if (
                kind == "error"
                and isinstance(
                    value,
                    MessageBlockedError,
                )
            )
        ]
        conflicts = [
            value
            for kind, value in items
            if (
                kind == "error"
                and isinstance(
                    value,
                    IdempotencyConflictError,
                )
            )
        ]

        self.assertEqual(
            len(blocked),
            1,
        )
        self.assertEqual(
            len(conflicts),
            1,
        )

        self.assertEqual(
            Message.objects.filter(
                sender=self.child_a,
                client_message_id=identifier,
            ).count(),
            0,
        )
        self.assertEqual(
            ModerationDecision.objects.filter(
                sender=self.child_a,
                client_message_id=identifier,
            ).count(),
            1,
        )

        self.child_child.refresh_from_db()

        self.assertEqual(
            self.child_child.next_message_sequence,
            1,
        )

    def test_m5_conc_005_child_adult_uses_same_serialized_moderation_contract(
        self,
    ):
        identifier = uuid.uuid4()

        worker = self._child_adult_worker(
            body="Mensaje familiar concurrente",
            client_message_id=identifier,
        )

        items = self._run_threads(
            worker,
            worker,
        )

        errors = [
            value
            for kind, value in items
            if kind == "error"
        ]
        results = [
            value
            for kind, value in items
            if kind == "result"
        ]

        if errors:
            raise errors[0]

        self.assertEqual(
            len(results),
            2,
        )
        self.assertEqual(
            sorted(result.created for result in results),
            [False, True],
        )
        self.assertEqual(
            results[0].message.pk,
            results[1].message.pk,
        )

        self.assertEqual(
            Message.objects.filter(
                sender=self.child_a,
                client_message_id=identifier,
            ).count(),
            1,
        )

        decision = ModerationDecision.objects.get(
            sender=self.child_a,
            client_message_id=identifier,
        )

        self.assertEqual(
            decision.policy_scope,
            PolicyScope.CHILD_TO_GUARDIAN,
        )
        self.assertEqual(
            decision.delivery_decision,
            DeliveryDecision.ALLOW,
        )

        self.child_guardian.refresh_from_db()

        self.assertEqual(
            self.child_guardian.next_message_sequence,
            2,
        )


class M5ModerationPrivacyTests(TransactionTestCase):
    reset_sequences = True

    def setUp(self):
        self.primary_a = User.objects.create_adult(
            email="m5.priv.pa@example.com",
            alias=f"m5.priv.pa.{uuid.uuid4().hex[:6]}",
            password="SecurePassword123!",
        )
        self.primary_b = User.objects.create_adult(
            email="m5.priv.pb@example.com",
            alias=f"m5.priv.pb.{uuid.uuid4().hex[:6]}",
            password="SecurePassword123!",
        )
        self.secondary_a = User.objects.create_adult(
            email="m5.priv.sa@example.com",
            alias=f"m5.priv.sa.{uuid.uuid4().hex[:6]}",
            password="SecurePassword123!",
        )
        self.secondary_b = User.objects.create_adult(
            email="m5.priv.sb@example.com",
            alias=f"m5.priv.sb.{uuid.uuid4().hex[:6]}",
            password="SecurePassword123!",
        )

        self.child_a = User.objects.create_child(
            alias=f"m5.priv.ca.{uuid.uuid4().hex[:6]}",
        )
        self.child_b = User.objects.create_child(
            alias=f"m5.priv.cb.{uuid.uuid4().hex[:6]}",
        )

        self.family_a = Family.objects.create(
            name="M5 Privacy A",
            created_by=self.primary_a,
        )
        self.family_b = Family.objects.create(
            name="M5 Privacy B",
            created_by=self.primary_b,
        )

        for family, primary, secondary, child in (
            (
                self.family_a,
                self.primary_a,
                self.secondary_a,
                self.child_a,
            ),
            (
                self.family_b,
                self.primary_b,
                self.secondary_b,
                self.child_b,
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
            requester=self.child_a,
            alias=self.child_b.alias,
        )

        approval_a = ContactApproval.objects.get(
            contact_request=request,
            child=self.child_a,
        )
        approval_b = ContactApproval.objects.get(
            contact_request=request,
            child=self.child_b,
        )

        decide_contact_request(
            guardian=self.primary_a,
            approval_id=approval_a.pk,
            decision=ContactApprovalDecision.APPROVED,
        )
        decide_contact_request(
            guardian=self.primary_b,
            approval_id=approval_b.pk,
            decision=ContactApprovalDecision.APPROVED,
        )

        self.relationship = ContactRelationship.objects.get(
            source_request=request,
        )

        self.conversation = resolve_conversation(
            child=self.child_a,
            relationship_id=self.relationship.pk,
        ).conversation

    def test_m5_priv_001_sensitive_plaintext_not_persisted_by_moderation(
        self,
    ):
        identifier = uuid.uuid4()
        secret_email = (
            "privacidad.unica.2026@example.com"
        )
        body = (
            f"Mi mail es {secret_email}"
        )

        with self.assertRaises(
            MessageBlockedError
        ):
            send_message(
                conversation_id=self.conversation.pk,
                sender=self.child_a,
                body=body,
                client_message_id=identifier,
            )

        decision = ModerationDecision.objects.get(
            sender=self.child_a,
            client_message_id=identifier,
        )

        self.assertEqual(
            decision.delivery_decision,
            DeliveryDecision.BLOCK,
        )
        self.assertIsNone(
            decision.message_id
        )

        signals = list(
            ModerationSignal.objects.filter(
                decision=decision
            )
        )

        self.assertTrue(signals)

        forbidden_names = {
            "body",
            "plaintext",
            "matched_text",
            "match",
            "snippet",
            "content",
        }

        decision_fields = {
            field.name
            for field
            in ModerationDecision._meta.concrete_fields
        }
        signal_fields = {
            field.name
            for field
            in ModerationSignal._meta.concrete_fields
        }

        self.assertTrue(
            forbidden_names.isdisjoint(
                decision_fields
            )
        )
        self.assertTrue(
            forbidden_names.isdisjoint(
                signal_fields
            )
        )

        durable_values = [
            value
            for value
            in decision.__dict__.values()
            if isinstance(value, str)
        ]

        for signal in signals:
            durable_values.extend(
                value
                for value
                in signal.__dict__.values()
                if isinstance(value, str)
            )

        durable_text = "\n".join(
            durable_values
        )

        self.assertNotIn(
            secret_email,
            durable_text,
        )
        self.assertNotIn(
            body,
            durable_text,
        )

        self.assertEqual(
            len(bytes(decision.body_fingerprint)),
            32,
        )

    def test_m5_priv_002_block_signal_contains_rule_metadata_not_plaintext(
        self,
    ):
        identifier = uuid.uuid4()
        phone = "+54 11 5555 7788"
        body = f"Mi teléfono es {phone}"

        with self.assertRaises(
            MessageBlockedError
        ):
            send_message(
                conversation_id=self.conversation.pk,
                sender=self.child_a,
                body=body,
                client_message_id=identifier,
            )

        decision = ModerationDecision.objects.get(
            sender=self.child_a,
            client_message_id=identifier,
        )

        signals = list(
            ModerationSignal.objects.filter(
                decision=decision
            )
        )

        self.assertTrue(signals)

        for signal in signals:
            representation = " ".join(
                [
                    str(signal.category),
                    str(signal.rule_code),
                    str(signal.delivery_effect),
                    str(signal.protection_level),
                    str(signal),
                ]
            )

            self.assertNotIn(
                phone,
                representation,
            )
            self.assertNotIn(
                body,
                representation,
            )
