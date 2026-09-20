import queue
import secrets
import threading
import time
import uuid
from unittest.mock import patch

from django.db import close_old_connections
from django.test import TransactionTestCase

from modules.accounts.models import User
from modules.contacts.models import (
    ContactApproval,
    ContactApprovalDecision,
    ContactRelationship,
    ContactRelationshipStatus,
)
from modules.contacts.services import (
    create_contact_request_by_alias,
    decide_contact_request,
    revoke_contact_relationship,
)

from modules.messaging.authorization import (
    current_communication_authorization,
)
from modules.families.models import (
    Family,
    FamilyMembership,
    GuardianRelationship,
    GuardianRole,
)
from modules.messaging.exceptions import (
    IdempotencyConflictError,
)
from modules.messaging.models import (
    Conversation,
    Message,
)
from modules.messaging.services import (
    resolve_conversation,
    send_message,
)


class StaticKeyProvider:
    """
    KeyProvider de tests.

    Evita depender de secretos del entorno en pruebas
    concurrentes y mantiene una KEK estable durante cada test.
    """

    def __init__(self):
        self._version = "test-concurrency-v1"
        self._key = secrets.token_bytes(32)

    @property
    def current_version(self):
        return self._version

    def get_kek(self, version):
        if version != self._version:
            raise RuntimeError(
                "Versión de KEK de test no disponible."
            )

        return self._key


class MessagingConcurrencyTests(TransactionTestCase):
    reset_sequences = True

    def setUp(self):
        self.provider = StaticKeyProvider()

        self.primary_a = User.objects.create_adult(
            email=(
                f"m4-conc-primary-a-"
                f"{uuid.uuid4().hex[:8]}@example.com"
            ),
            alias=f"m4.conc.primary.a.{uuid.uuid4().hex[:8]}",
            password="SecurePassword123!",
        )
        self.primary_b = User.objects.create_adult(
            email=(
                f"m4-conc-primary-b-"
                f"{uuid.uuid4().hex[:8]}@example.com"
            ),
            alias=f"m4.conc.primary.b.{uuid.uuid4().hex[:8]}",
            password="SecurePassword123!",
        )

        self.child_a = User.objects.create_child(
            alias=f"m4.conc.child.a.{uuid.uuid4().hex[:8]}",
        )
        self.child_b = User.objects.create_child(
            alias=f"m4.conc.child.b.{uuid.uuid4().hex[:8]}",
        )

        self.family_a = Family.objects.create(
            name="M4 Concurrency Family A",
            created_by=self.primary_a,
        )
        self.family_b = Family.objects.create(
            name="M4 Concurrency Family B",
            created_by=self.primary_b,
        )


        # M4.5 — Configuración familiar para pruebas de concurrencia.
        # Los PRIMARY, menores y familias ya fueron creados.

        self.secondary_a = User.objects.create_adult(
            email=(
                f"m4-conc-secondary-a-"
                f"{uuid.uuid4().hex[:8]}@example.com"
            ),
            alias=(
                f"m4.conc.secondary.a."
                f"{uuid.uuid4().hex[:8]}"
            ),
            password="SecurePassword123!",
        )

        self.secondary_b = User.objects.create_adult(
            email=(
                f"m4-conc-secondary-b-"
                f"{uuid.uuid4().hex[:8]}@example.com"
            ),
            alias=(
                f"m4.conc.secondary.b."
                f"{uuid.uuid4().hex[:8]}"
            ),
            password="SecurePassword123!",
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

    def _thread_send(
        self,
        *,
        output,
        barrier=None,
        body,
        client_message_id,
    ):
        close_old_connections()

        try:
            if barrier is not None:
                barrier.wait(timeout=10)

            sender = User.objects.get(
                pk=self.child_a.pk,
            )

            result = send_message(
                conversation_id=self.conversation.pk,
                sender=sender,
                body=body,
                client_message_id=client_message_id,
                key_provider=self.provider,
            )

            output.put(
                ("result", result)
            )
        except BaseException as exc:
            output.put(
                ("error", exc)
            )
        finally:
            close_old_connections()

    def _collect(self, output, expected):
        items = []

        for _ in range(expected):
            items.append(
                output.get(timeout=15)
            )

        return items

    def test_m4_conc_seq_001_two_concurrent_sends_get_sequences_one_two(
        self,
    ):
        output = queue.Queue()
        barrier = threading.Barrier(3)

        threads = [
            threading.Thread(
                target=self._thread_send,
                kwargs={
                    "output": output,
                    "barrier": barrier,
                    "body": f"Concurrente {number}",
                    "client_message_id": uuid.uuid4(),
                },
                name=f"sender-{number}",
            )
            for number in (1, 2)
        ]

        for thread in threads:
            thread.start()

        barrier.wait(timeout=10)

        for thread in threads:
            thread.join(timeout=15)
            self.assertFalse(thread.is_alive())

        items = self._collect(
            output,
            expected=2,
        )

        errors = [
            value
            for kind, value in items
            if kind == "error"
        ]

        if errors:
            raise errors[0]

        self.assertEqual(
            list(
                Message.objects
                .filter(conversation=self.conversation)
                .order_by("sequence")
                .values_list("sequence", flat=True)
            ),
            [1, 2],
        )

        self.conversation.refresh_from_db()

        self.assertEqual(
            self.conversation.next_message_sequence,
            3,
        )

    def test_m4_conc_seq_002_many_concurrent_sends_are_contiguous(
        self,
    ):
        send_count = 8

        output = queue.Queue()
        barrier = threading.Barrier(
            send_count + 1
        )

        threads = []

        for number in range(send_count):
            thread = threading.Thread(
                target=self._thread_send,
                kwargs={
                    "output": output,
                    "barrier": barrier,
                    "body": f"Concurrente masivo {number}",
                    "client_message_id": uuid.uuid4(),
                },
                name=f"bulk-sender-{number}",
            )
            threads.append(thread)
            thread.start()

        barrier.wait(timeout=10)

        for thread in threads:
            thread.join(timeout=20)
            self.assertFalse(thread.is_alive())

        items = self._collect(
            output,
            expected=send_count,
        )

        errors = [
            value
            for kind, value in items
            if kind == "error"
        ]

        if errors:
            raise errors[0]

        sequences = list(
            Message.objects
            .filter(conversation=self.conversation)
            .order_by("sequence")
            .values_list("sequence", flat=True)
        )

        self.assertEqual(
            sequences,
            list(range(1, send_count + 1)),
        )

        self.assertEqual(
            len(set(sequences)),
            send_count,
        )

        self.conversation.refresh_from_db()

        self.assertEqual(
            self.conversation.next_message_sequence,
            send_count + 1,
        )

    def test_m4_conc_seq_003_same_idempotency_key_creates_one_message(
        self,
    ):
        output = queue.Queue()
        barrier = threading.Barrier(3)
        client_id = uuid.uuid4()

        threads = [
            threading.Thread(
                target=self._thread_send,
                kwargs={
                    "output": output,
                    "barrier": barrier,
                    "body": "Retry concurrente idéntico",
                    "client_message_id": client_id,
                },
                name=f"idem-sender-{number}",
            )
            for number in (1, 2)
        ]

        for thread in threads:
            thread.start()

        barrier.wait(timeout=10)

        for thread in threads:
            thread.join(timeout=15)
            self.assertFalse(thread.is_alive())

        items = self._collect(
            output,
            expected=2,
        )

        errors = [
            value
            for kind, value in items
            if kind == "error"
        ]

        if errors:
            raise errors[0]

        results = [
            value
            for kind, value in items
            if kind == "result"
        ]

        self.assertEqual(len(results), 2)

        self.assertEqual(
            {result.message.pk for result in results},
            {results[0].message.pk},
        )

        self.assertEqual(
            sorted(result.created for result in results),
            [False, True],
        )

        self.assertEqual(
            Message.objects.filter(
                sender=self.child_a,
                client_message_id=client_id,
            ).count(),
            1,
        )

        self.conversation.refresh_from_db()

        self.assertEqual(
            self.conversation.next_message_sequence,
            2,
        )

    def test_m4_conc_seq_004_same_key_different_bodies_create_and_conflict(
        self,
    ):
        output = queue.Queue()
        barrier = threading.Barrier(3)
        client_id = uuid.uuid4()

        threads = [
            threading.Thread(
                target=self._thread_send,
                kwargs={
                    "output": output,
                    "barrier": barrier,
                    "body": body,
                    "client_message_id": client_id,
                },
                name=f"conflict-sender-{number}",
            )
            for number, body in (
                (1, "Contenido A"),
                (2, "Contenido B"),
            )
        ]

        for thread in threads:
            thread.start()

        barrier.wait(timeout=10)

        for thread in threads:
            thread.join(timeout=15)
            self.assertFalse(thread.is_alive())

        items = self._collect(
            output,
            expected=2,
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

        self.assertEqual(len(results), 1)
        self.assertEqual(len(errors), 1)
        self.assertTrue(results[0].created)
        self.assertIsInstance(
            errors[0],
            IdempotencyConflictError,
        )

        self.assertEqual(
            Message.objects.filter(
                sender=self.child_a,
                client_message_id=client_id,
            ).count(),
            1,
        )

        self.conversation.refresh_from_db()

        self.assertEqual(
            self.conversation.next_message_sequence,
            2,
        )

    def test_m4_conc_seq_005_rollback_does_not_leave_sequence_gap(
        self,
    ):
        first_output = queue.Queue()
        second_output = queue.Queue()

        failing_save_reached = threading.Event()
        allow_failure = threading.Event()
        second_started = threading.Event()
        second_completed = threading.Event()

        original_save = Conversation.save

        def controlled_save(instance, *args, **kwargs):
            if (
                threading.current_thread().name
                == "rollback-sender"
                and instance.pk == self.conversation.pk
                and instance.next_message_sequence == 2
            ):
                failing_save_reached.set()

                if not allow_failure.wait(timeout=10):
                    raise RuntimeError(
                        "Timeout esperando liberar rollback."
                    )

                raise RuntimeError(
                    "Fallo concurrente simulado."
                )

            return original_save(
                instance,
                *args,
                **kwargs,
            )

        def failing_worker():
            close_old_connections()

            try:
                sender = User.objects.get(
                    pk=self.child_a.pk,
                )

                send_message(
                    conversation_id=self.conversation.pk,
                    sender=sender,
                    body="Debe hacer rollback",
                    client_message_id=uuid.uuid4(),
                    key_provider=self.provider,
                )
            except BaseException as exc:
                first_output.put(
                    ("error", exc)
                )
            finally:
                close_old_connections()

        def successful_worker():
            close_old_connections()
            second_started.set()

            try:
                sender = User.objects.get(
                    pk=self.child_a.pk,
                )

                result = send_message(
                    conversation_id=self.conversation.pk,
                    sender=sender,
                    body="Debe sobrevivir",
                    client_message_id=uuid.uuid4(),
                    key_provider=self.provider,
                )

                second_output.put(
                    ("result", result)
                )
            except BaseException as exc:
                second_output.put(
                    ("error", exc)
                )
            finally:
                second_completed.set()
                close_old_connections()

        with patch.object(
            Conversation,
            "save",
            new=controlled_save,
        ):
            first = threading.Thread(
                target=failing_worker,
                name="rollback-sender",
            )
            first.start()

            self.assertTrue(
                failing_save_reached.wait(timeout=10)
            )

            second = threading.Thread(
                target=successful_worker,
                name="normal-sender",
            )
            second.start()

            self.assertTrue(
                second_started.wait(timeout=5)
            )

            # Mientras la primera transacción mantiene el gate,
            # la segunda no puede finalizar.
            self.assertFalse(
                second_completed.wait(timeout=0.2)
            )

            allow_failure.set()

            first.join(timeout=15)
            second.join(timeout=15)

            self.assertFalse(first.is_alive())
            self.assertFalse(second.is_alive())

        first_kind, first_value = first_output.get(
            timeout=5
        )
        second_kind, second_value = second_output.get(
            timeout=5
        )

        self.assertEqual(first_kind, "error")
        self.assertIsInstance(
            first_value,
            RuntimeError,
        )

        if second_kind == "error":
            raise second_value

        self.assertTrue(second_value.created)
        self.assertEqual(
            second_value.message.sequence,
            1,
        )

        self.assertEqual(
            list(
                Message.objects
                .filter(conversation=self.conversation)
                .values_list("sequence", flat=True)
            ),
            [1],
        )

        self.conversation.refresh_from_db()

        self.assertEqual(
            self.conversation.next_message_sequence,
            2,
        )

    def test_m4_conc_seq_006_send_and_revoke_are_serialized(
        self,
    ):
        send_output = queue.Queue()
        revoke_output = queue.Queue()

        send_inside_gate = threading.Event()
        allow_send = threading.Event()
        revoke_started = threading.Event()
        revoke_completed = threading.Event()

        # M4.5 — Interceptar la autorización efectiva utilizada
        # actualmente por send_message().
        #
        # El resolver se ejecuta dentro de authorization_transaction(),
        # después de adquirir el advisory lock compartido.

        real_authorization = current_communication_authorization

        def controlled_authorization(
            *,
            child_id,
            counterpart_id,
            now=None,
        ):
            if (
                threading.current_thread().name
                == "serialized-sender"
            ):
                send_inside_gate.set()

                if not allow_send.wait(timeout=10):
                    raise RuntimeError(
                        "Timeout esperando liberar send."
                    )

            return real_authorization(
                child_id=child_id,
                counterpart_id=counterpart_id,
                now=now,
            )

        def sender_worker():
            close_old_connections()

            try:
                sender = User.objects.get(
                    pk=self.child_a.pk,
                )

                result = send_message(
                    conversation_id=self.conversation.pk,
                    sender=sender,
                    body="Mensaje antes de revocar",
                    client_message_id=uuid.uuid4(),
                    key_provider=self.provider,
                )

                send_output.put(
                    ("result", result)
                )
            except BaseException as exc:
                send_output.put(
                    ("error", exc)
                )
            finally:
                close_old_connections()

        def revoke_worker():
            close_old_connections()
            revoke_started.set()

            try:
                guardian = User.objects.get(
                    pk=self.primary_a.pk,
                )

                relationship = revoke_contact_relationship(
                    guardian=guardian,
                    relationship_id=self.relationship.pk,
                )

                revoke_output.put(
                    ("result", relationship)
                )
            except BaseException as exc:
                revoke_output.put(
                    ("error", exc)
                )
            finally:
                revoke_completed.set()
                close_old_connections()

        with patch(
            "modules.messaging.services.current_communication_authorization",
            new=controlled_authorization,
        ):
            sender_thread = threading.Thread(
                target=sender_worker,
                name="serialized-sender",
            )
            sender_thread.start()

            # Este punto sólo se alcanza una vez que send_message
            # ya ingresó en authorization_transaction().
            self.assertTrue(
                send_inside_gate.wait(timeout=10)
            )

            revoke_thread = threading.Thread(
                target=revoke_worker,
                name="serialized-revoker",
            )
            revoke_thread.start()

            self.assertTrue(
                revoke_started.wait(timeout=5)
            )

            # revoke_contact_relationship usa el mismo advisory
            # gate y debe quedar esperando al send.
            self.assertFalse(
                revoke_completed.wait(timeout=0.2)
            )

            allow_send.set()

            sender_thread.join(timeout=15)
            revoke_thread.join(timeout=15)

            self.assertFalse(
                sender_thread.is_alive()
            )
            self.assertFalse(
                revoke_thread.is_alive()
            )

        send_kind, send_value = send_output.get(
            timeout=5
        )
        revoke_kind, revoke_value = revoke_output.get(
            timeout=5
        )

        if send_kind == "error":
            raise send_value

        if revoke_kind == "error":
            raise revoke_value

        self.assertTrue(send_value.created)
        self.assertEqual(
            send_value.message.sequence,
            1,
        )

        self.relationship.refresh_from_db()

        self.assertEqual(
            self.relationship.status,
            ContactRelationshipStatus.REVOKED,
        )

        self.assertEqual(
            Message.objects.filter(
                conversation=self.conversation,
            ).count(),
            1,
        )

        self.conversation.refresh_from_db()

        self.assertEqual(
            self.conversation.next_message_sequence,
            2,
        )
