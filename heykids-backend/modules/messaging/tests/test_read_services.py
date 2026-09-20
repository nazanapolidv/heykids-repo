import secrets
import uuid
from dataclasses import asdict

from django.core import signing
from django.test import SimpleTestCase, TestCase

from modules.accounts.models import User
from modules.contacts.models import (
    ContactApproval,
    ContactApprovalDecision,
    ContactRelationship,
)
from modules.contacts.services import (
    block_contact,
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
    CryptoIntegrityError,
    encrypt_message_for_authorization,
    unwrap_dek,
)
from modules.messaging.exceptions import (
    ConversationNotFoundError,
    InvalidCursorError,
    MessagingInvalidRequestError,
)
from modules.messaging.models import Message, Conversation
from modules.messaging.pagination import (
    CONVERSATION_CURSOR_SALT,
    CONVERSATION_CURSOR_VERSION,
    MESSAGE_CURSOR_SALT,
    MESSAGE_CURSOR_VERSION,
    decode_conversation_cursor,
    decode_message_cursor,
    encode_conversation_cursor,
    encode_message_cursor,
)
from modules.messaging.read_services import (
    get_conversation_for_child,
    get_conversation_page_for_child,
    get_message_page_for_child,
    list_conversations_for_child,
    list_messages_for_child,
)
from modules.messaging.services import (
    resolve_conversation,
    send_message,
    _get_or_create_active_key,
)
from modules.messaging.supervision_services import (
    get_supervised_message_page,
)

class StaticKeyProvider:
    def __init__(self):
        self._version = "test-read-v1"
        self._key = secrets.token_bytes(32)

    @property
    def current_version(self):
        return self._version

    def get_kek(self, version):
        if version != self._version:
            raise RuntimeError(
                "KEK de test no disponible."
            )

        return self._key


class MessagingReadServiceTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.primary_a = User.objects.create_adult(
            email="m4-read-primary-a@example.com",
            alias="m4.read.primary.a",
            password="SecurePassword123!",
        )
        cls.primary_b = User.objects.create_adult(
            email="m4-read-primary-b@example.com",
            alias="m4.read.primary.b",
            password="SecurePassword123!",
        )

        cls.child_a = User.objects.create_child(
            alias="m4.read.child.a",
        )
        cls.child_b = User.objects.create_child(
            alias="m4.read.child.b",
        )

        cls.family_a = Family.objects.create(
            name="M4 Read Family A",
            created_by=cls.primary_a,
        )
        cls.family_b = Family.objects.create(
            name="M4 Read Family B",
            created_by=cls.primary_b,
        )


        # M4.5 — Tutores secundarios para las pruebas
        # históricas de lectura CHILD_CHILD.

        cls.secondary_a = User.objects.create_adult(
            email="m4-read-secondary-a@example.com",
            alias="m4.read.secondary.a",
            password="SecurePassword123!",
        )

        cls.secondary_b = User.objects.create_adult(
            email="m4-read-secondary-b@example.com",
            alias="m4.read.secondary.b",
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

        cls.relationship = (
            ContactRelationship.objects.get(
                source_request=request,
            )
        )

    def setUp(self):
        self.provider = StaticKeyProvider()

    def _resolve(self):
        return resolve_conversation(
            child=self.child_a,
            relationship_id=self.relationship.pk,
        ).conversation

    def _send(
        self,
        *,
        conversation,
        sender=None,
        body="Hola",
        client_message_id=None,
    ):
        return send_message(
            conversation_id=conversation.pk,
            sender=sender or self.child_a,
            body=body,
            client_message_id=(
                client_message_id or uuid.uuid4()
            ),
            key_provider=self.provider,
        )

    def _create_second_conversation(self):
        child_c = User.objects.create_child(
            alias=(
                "m4.read.child.c."
                f"{uuid.uuid4().hex[:8]}"
            ),
        )

        FamilyMembership.objects.create(
            family=self.family_a,
            user=child_c,
        )

        GuardianRelationship.objects.create(
            family=self.family_a,
            guardian=self.primary_a,
            child=child_c,
            role=GuardianRole.PRIMARY,
            created_by=self.primary_a,
        )

        GuardianRelationship.objects.create(
            family=self.family_a,
            guardian=self.secondary_a,
            child=child_c,
            role=GuardianRole.SECONDARY,
            created_by=self.primary_a,
        )

        request = create_contact_request_by_alias(
            requester=self.child_a,
            alias=child_c.alias,
        )

        approval_a = ContactApproval.objects.get(
            contact_request=request,
            child=self.child_a,
        )
        approval_c = ContactApproval.objects.get(
            contact_request=request,
            child=child_c,
        )

        decide_contact_request(
            guardian=self.primary_a,
            approval_id=approval_a.pk,
            decision=ContactApprovalDecision.APPROVED,
        )
        decide_contact_request(
            guardian=self.primary_a,
            approval_id=approval_c.pk,
            decision=ContactApprovalDecision.APPROVED,
        )

        relationship = ContactRelationship.objects.get(
            source_request=request,
        )

        conversation = resolve_conversation(
            child=self.child_a,
            relationship_id=relationship.pk,
        ).conversation

        return child_c, conversation

    def test_read_001_get_conversation_returns_public_view(
        self,
    ):
        conversation = self._resolve()

        view = get_conversation_for_child(
            child=self.child_a,
            conversation_id=conversation.pk,
        )

        self.assertEqual(
            view.id,
            conversation.pk,
        )
        self.assertEqual(
            view.counterpart_alias,
            self.child_b.alias,
        )
        self.assertTrue(
            view.communication_enabled
        )
        self.assertIsNone(
            view.last_message_at
        )

    def test_read_002_conversations_with_messages_sort_before_empty(
        self,
    ):
        first = self._resolve()
        _, second = (
            self._create_second_conversation()
        )

        self._send(
            conversation=first,
            body="Tiene actividad",
        )

        views = list_conversations_for_child(
            child=self.child_a,
        )

        self.assertEqual(
            [view.id for view in views],
            [
                first.pk,
                second.pk,
            ],
        )

    def test_read_003_messages_are_decrypted_in_sequence_order(
        self,
    ):
        conversation = self._resolve()

        self._send(
            conversation=conversation,
            body="Uno",
        )
        self._send(
            conversation=conversation,
            body="Dos",
            sender=self.child_b,
        )
        self._send(
            conversation=conversation,
            body="Tres",
        )

        views = list_messages_for_child(
            child=self.child_a,
            conversation_id=conversation.pk,
            key_provider=self.provider,
        )

        self.assertEqual(
            [view.sequence for view in views],
            [1, 2, 3],
        )
        self.assertEqual(
            [view.body for view in views],
            [
                "Uno",
                "Dos",
                "Tres",
            ],
        )

    def test_read_004_client_message_id_is_visible_only_to_sender(
        self,
    ):
        conversation = self._resolve()
        client_id = uuid.uuid4()

        self._send(
            conversation=conversation,
            body="Privacidad de idempotencia",
            client_message_id=client_id,
        )

        sender_view = list_messages_for_child(
            child=self.child_a,
            conversation_id=conversation.pk,
            key_provider=self.provider,
        )[0]

        recipient_view = list_messages_for_child(
            child=self.child_b,
            conversation_id=conversation.pk,
            key_provider=self.provider,
        )[0]

        self.assertEqual(
            sender_view.client_message_id,
            client_id,
        )
        self.assertIsNone(
            recipient_view.client_message_id
        )

    def test_read_005_sent_by_me_is_relative_to_reader(
        self,
    ):
        conversation = self._resolve()

        self._send(
            conversation=conversation,
            sender=self.child_a,
            body="Desde A",
        )
        self._send(
            conversation=conversation,
            sender=self.child_b,
            body="Desde B",
        )

        for_a = list_messages_for_child(
            child=self.child_a,
            conversation_id=conversation.pk,
            key_provider=self.provider,
        )

        for_b = list_messages_for_child(
            child=self.child_b,
            conversation_id=conversation.pk,
            key_provider=self.provider,
        )

        self.assertEqual(
            [view.sent_by_me for view in for_a],
            [True, False],
        )
        self.assertEqual(
            [view.sent_by_me for view in for_b],
            [False, True],
        )

    def test_read_006_foreign_conversation_is_not_exposed(
        self,
    ):
        conversation = self._resolve()

        outsider = User.objects.create_child(
            alias=(
                "m4.read.outsider."
                f"{uuid.uuid4().hex[:8]}"
            ),
        )

        with self.assertRaises(
            ConversationNotFoundError
        ):
            get_conversation_for_child(
                child=outsider,
                conversation_id=conversation.pk,
            )

        with self.assertRaises(
            ConversationNotFoundError
        ):
            list_messages_for_child(
                child=outsider,
                conversation_id=conversation.pk,
                key_provider=self.provider,
            )

    def test_read_007_conversation_list_is_scoped_to_participant(
        self,
    ):
        self._resolve()

        outsider = User.objects.create_child(
            alias=(
                "m4.read.outsider.list."
                f"{uuid.uuid4().hex[:8]}"
            ),
        )

        views = list_conversations_for_child(
            child=outsider,
        )

        self.assertEqual(
            views,
            [],
        )

    def test_read_008_revocation_preserves_history_but_disables_send_state(
        self,
    ):
        conversation = self._resolve()

        self._send(
            conversation=conversation,
            body="Histórico revocado",
        )

        revoke_contact_relationship(
            guardian=self.primary_a,
            relationship_id=self.relationship.pk,
        )

        conversation_view = (
            get_conversation_for_child(
                child=self.child_a,
                conversation_id=conversation.pk,
            )
        )

        history = list_messages_for_child(
            child=self.child_a,
            conversation_id=conversation.pk,
            key_provider=self.provider,
        )

        self.assertFalse(
            conversation_view.communication_enabled
        )
        self.assertEqual(
            [item.body for item in history],
            ["Histórico revocado"],
        )

    def test_read_009_block_preserves_history_but_disables_send_state(
        self,
    ):
        conversation = self._resolve()

        self._send(
            conversation=conversation,
            body="Histórico bloqueado",
        )

        block_contact(
            blocker=self.child_a,
            relationship_id=self.relationship.pk,
        )

        conversation_view = (
            get_conversation_for_child(
                child=self.child_b,
                conversation_id=conversation.pk,
            )
        )

        history = list_messages_for_child(
            child=self.child_b,
            conversation_id=conversation.pk,
            key_provider=self.provider,
        )

        self.assertFalse(
            conversation_view.communication_enabled
        )
        self.assertEqual(
            [item.body for item in history],
            ["Histórico bloqueado"],
        )

    def test_read_010_last_message_at_is_latest_message_timestamp(
        self,
    ):
        conversation = self._resolve()

        self._send(
            conversation=conversation,
            body="Primero",
        )
        second = self._send(
            conversation=conversation,
            body="Último",
        )

        second.message.refresh_from_db()

        view = get_conversation_for_child(
            child=self.child_a,
            conversation_id=conversation.pk,
        )

        self.assertEqual(
            view.last_message_at,
            second.message.created_at,
        )

    def test_read_011_corrupted_ciphertext_fails_closed(
        self,
    ):
        conversation = self._resolve()

        result = self._send(
            conversation=conversation,
            body="Contenido autenticado",
        )

        message = Message.objects.get(
            pk=result.message.pk,
        )

        corrupted = bytearray(
            bytes(message.ciphertext)
        )
        corrupted[0] ^= 1

        Message.objects.filter(
            pk=message.pk,
        ).update(
            ciphertext=bytes(corrupted)
        )

        with self.assertRaises(
            CryptoIntegrityError
        ):
            list_messages_for_child(
                child=self.child_a,
                conversation_id=conversation.pk,
                key_provider=self.provider,
            )

    def test_read_012_dtos_do_not_expose_crypto_or_internal_authorization(
        self,
    ):
        conversation = self._resolve()

        self._send(
            conversation=conversation,
            body="Vista pública",
        )

        conversation_view = (
            get_conversation_for_child(
                child=self.child_a,
                conversation_id=conversation.pk,
            )
        )
        message_view = list_messages_for_child(
            child=self.child_a,
            conversation_id=conversation.pk,
            key_provider=self.provider,
        )[0]

        forbidden = {
            "authorization_relationship_id",
            "conversation_key_id",
            "ciphertext",
            "nonce",
            "kek_version",
            "wrapped_dek",
            "wrap_nonce",
        }

        self.assertTrue(
            forbidden.isdisjoint(
                asdict(conversation_view)
            )
        )
        self.assertTrue(
            forbidden.isdisjoint(
                asdict(message_view)
            )
        )

    def test_cursor_005_default_page_returns_latest_messages_ascending(
        self,
    ):
        conversation = self._resolve()

        for number in range(1, 6):
            self._send(
                conversation=conversation,
                body=f"Mensaje {number}",
            )

        page = get_message_page_for_child(
            child=self.child_a,
            conversation_id=conversation.pk,
            limit=3,
            key_provider=self.provider,
        )

        self.assertEqual(
            [
                item.message.sequence
                for item in page.results
            ],
            [3, 4, 5],
        )
        self.assertTrue(page.has_more)
        self.assertIsNotNone(page.next_cursor)

        next_position = decode_message_cursor(
            page.next_cursor,
            expected_conversation_id=conversation.pk,
        )

        self.assertEqual(
            next_position.sequence,
            3,
        )

        for item in page.results:
            position = decode_message_cursor(
                item.cursor,
                expected_conversation_id=conversation.pk,
            )

            self.assertEqual(
                position.sequence,
                item.message.sequence,
            )
            self.assertEqual(
                position.message_id,
                item.message.id,
            )

    def test_cursor_006_before_returns_older_messages_ascending(
        self,
    ):
        conversation = self._resolve()

        results = [
            self._send(
                conversation=conversation,
                body=f"Mensaje {number}",
            )
            for number in range(1, 6)
        ]

        anchor = results[3].message

        before = encode_message_cursor(
            conversation_id=conversation.pk,
            sequence=anchor.sequence,
            message_id=anchor.pk,
        )

        page = get_message_page_for_child(
            child=self.child_a,
            conversation_id=conversation.pk,
            before=before,
            limit=2,
            key_provider=self.provider,
        )

        self.assertEqual(
            [
                item.message.sequence
                for item in page.results
            ],
            [2, 3],
        )
        self.assertTrue(page.has_more)

        next_position = decode_message_cursor(
            page.next_cursor,
            expected_conversation_id=conversation.pk,
        )

        self.assertEqual(
            next_position.sequence,
            2,
        )

    def test_cursor_007_after_returns_newer_messages_ascending(
        self,
    ):
        conversation = self._resolve()

        results = [
            self._send(
                conversation=conversation,
                body=f"Mensaje {number}",
            )
            for number in range(1, 6)
        ]

        anchor = results[1].message

        after = encode_message_cursor(
            conversation_id=conversation.pk,
            sequence=anchor.sequence,
            message_id=anchor.pk,
        )

        page = get_message_page_for_child(
            child=self.child_a,
            conversation_id=conversation.pk,
            after=after,
            limit=2,
            key_provider=self.provider,
        )

        self.assertEqual(
            [
                item.message.sequence
                for item in page.results
            ],
            [3, 4],
        )
        self.assertTrue(page.has_more)

        next_position = decode_message_cursor(
            page.next_cursor,
            expected_conversation_id=conversation.pk,
        )

        self.assertEqual(
            next_position.sequence,
            4,
        )

    def test_cursor_008_before_and_after_are_mutually_exclusive(
        self,
    ):
        conversation = self._resolve()

        result = self._send(
            conversation=conversation,
            body="Anchor",
        )

        cursor = encode_message_cursor(
            conversation_id=conversation.pk,
            sequence=result.message.sequence,
            message_id=result.message.pk,
        )

        with self.assertRaises(
            MessagingInvalidRequestError
        ):
            get_message_page_for_child(
                child=self.child_a,
                conversation_id=conversation.pk,
                before=cursor,
                after=cursor,
                key_provider=self.provider,
            )

    def test_cursor_009_limit_must_be_between_one_and_one_hundred(
        self,
    ):
        conversation = self._resolve()

        for invalid_limit in (
            0,
            101,
            -1,
            True,
            "50",
        ):
            with self.subTest(
                invalid_limit=invalid_limit
            ):
                with self.assertRaises(
                    MessagingInvalidRequestError
                ):
                    get_message_page_for_child(
                        child=self.child_a,
                        conversation_id=conversation.pk,
                        limit=invalid_limit,
                        key_provider=self.provider,
                    )

    def test_cursor_010_scope_is_checked_before_cursor_validation(
        self,
    ):
        conversation = self._resolve()

        outsider = User.objects.create_child(
            alias=(
                "m4.cursor.out."
                f"{uuid.uuid4().hex[:8]}"
            ),
        )

        with self.assertRaises(
            ConversationNotFoundError
        ):
            get_message_page_for_child(
                child=outsider,
                conversation_id=conversation.pk,
                before="cursor-totalmente-invalido",
                key_provider=self.provider,
            )

    def test_cursor_011_signed_cursor_must_reference_real_anchor(
        self,
    ):
        conversation = self._resolve()

        result = self._send(
            conversation=conversation,
            body="Anchor real",
        )

        cursor = encode_message_cursor(
            conversation_id=conversation.pk,
            sequence=result.message.sequence,
            message_id=uuid.uuid4(),
        )

        with self.assertRaises(
            InvalidCursorError
        ):
            get_message_page_for_child(
                child=self.child_a,
                conversation_id=conversation.pk,
                before=cursor,
                key_provider=self.provider,
            )


    def test_inbox_cursor_001_orders_and_paginates_without_duplicates(
        self,
    ):
        first = self._resolve()
        _, second = self._create_second_conversation()
        _, third = self._create_second_conversation()

        self._send(
            conversation=first,
            body="Actividad 1",
        )
        self._send(
            conversation=second,
            body="Actividad 2",
        )

        page_1 = get_conversation_page_for_child(
            child=self.child_a,
            limit=1,
        )

        self.assertEqual(
            len(page_1.results),
            1,
        )
        self.assertEqual(
            page_1.results[0].id,
            second.pk,
        )
        self.assertTrue(page_1.has_more)
        self.assertIsNotNone(
            page_1.next_cursor
        )

        page_2 = get_conversation_page_for_child(
            child=self.child_a,
            cursor=page_1.next_cursor,
            limit=1,
        )

        self.assertEqual(
            [view.id for view in page_2.results],
            [first.pk],
        )
        self.assertTrue(page_2.has_more)

        page_3 = get_conversation_page_for_child(
            child=self.child_a,
            cursor=page_2.next_cursor,
            limit=1,
        )

        self.assertEqual(
            [view.id for view in page_3.results],
            [third.pk],
        )
        self.assertFalse(page_3.has_more)
        self.assertIsNone(
            page_3.next_cursor
        )

        ids = [
            page_1.results[0].id,
            page_2.results[0].id,
            page_3.results[0].id,
        ]

        self.assertEqual(
            len(ids),
            len(set(ids)),
        )

    def test_inbox_cursor_002_message_conversations_precede_empty(
        self,
    ):
        first = self._resolve()
        _, empty = self._create_second_conversation()

        self._send(
            conversation=first,
            body="Con actividad",
        )

        page = get_conversation_page_for_child(
            child=self.child_a,
            limit=2,
        )

        self.assertEqual(
            [view.id for view in page.results],
            [
                first.pk,
                empty.pk,
            ],
        )

    def test_inbox_cursor_003_cursor_remains_valid_if_inbox_reorders(
        self,
    ):
        first = self._resolve()
        _, second = self._create_second_conversation()
        _, third = self._create_second_conversation()

        self._send(
            conversation=first,
            body="Primero",
        )
        self._send(
            conversation=second,
            body="Segundo",
        )

        page_1 = get_conversation_page_for_child(
            child=self.child_a,
            limit=1,
        )

        self.assertEqual(
            page_1.results[0].id,
            second.pk,
        )

        # El inbox es live. La Conversation que funcionó
        # como anchor puede cambiar de posición después.
        self._send(
            conversation=second,
            body="Nueva actividad",
        )

        page_2 = get_conversation_page_for_child(
            child=self.child_a,
            cursor=page_1.next_cursor,
            limit=1,
        )

        self.assertEqual(
            page_2.results[0].id,
            first.pk,
        )

        self.assertNotEqual(
            page_2.results[0].id,
            third.pk,
        )

    def test_inbox_cursor_004_invalid_cursor_fails_closed(
        self,
    ):
        self._resolve()

        with self.assertRaises(
            InvalidCursorError
        ):
            get_conversation_page_for_child(
                child=self.child_a,
                cursor="cursor-invalido",
            )


    def test_m45_supervision_decrypts_legacy_aad_v1(self):
        """La supervisión conserva el contrato criptográfico histórico de M4."""

        conversation = Conversation.objects.create(
            pair=self.relationship.pair,
        )

        key = _get_or_create_active_key(
            conversation=conversation,
            key_provider=self.provider,
        )

        dek = unwrap_dek(
            wrapped_dek=bytes(key.wrapped_dek),
            nonce=bytes(key.wrap_nonce),
            conversation_key_id=key.pk,
            conversation_id=key.conversation_id,
            key_version=key.version,
            kek_version=key.kek_version,
            key_provider=self.provider,
        )

        message_id = uuid.uuid4()
        client_message_id = uuid.uuid4()

        encrypted = encrypt_message_for_authorization(
            plaintext="Mensaje histórico AAD v1",
            dek=dek,
            aad_version=1,
            message_id=message_id,
            conversation_id=conversation.pk,
            sender_id=self.child_a.pk,
            client_message_id=client_message_id,
            conversation_key_id=key.pk,
            authorization_relationship_id=self.relationship.pk,
        )

        message = Message.objects.create(
            id=message_id,
            conversation=conversation,
            sequence=1,
            sender=self.child_a,
            authorization_relationship=self.relationship,
            aad_version=1,
            client_message_id=client_message_id,
            conversation_key=key,
            ciphertext=encrypted.ciphertext,
            nonce=encrypted.nonce,
        )

        page = get_supervised_message_page(
            guardian=self.primary_a,
            child_id=self.child_a.pk,
            conversation_id=conversation.pk,
            key_provider=self.provider,
        )

        self.assertEqual(
            len(page.results),
            1,
        )

        self.assertEqual(
            page.results[0].message.id,
            message.pk,
        )

        self.assertEqual(
            page.results[0].message.body,
            "Mensaje histórico AAD v1",
        )

class MessageCursorUnitTests(SimpleTestCase):
    def test_cursor_001_roundtrip(self):
        conversation_id = uuid.uuid4()
        message_id = uuid.uuid4()

        encoded = encode_message_cursor(
            conversation_id=conversation_id,
            sequence=153,
            message_id=message_id,
        )

        decoded = decode_message_cursor(
            encoded,
            expected_conversation_id=conversation_id,
        )

        self.assertEqual(
            decoded.conversation_id,
            conversation_id,
        )
        self.assertEqual(
            decoded.sequence,
            153,
        )
        self.assertEqual(
            decoded.message_id,
            message_id,
        )

    def test_cursor_002_tampered_signature_is_rejected(self):
        encoded = encode_message_cursor(
            conversation_id=uuid.uuid4(),
            sequence=1,
            message_id=uuid.uuid4(),
        )

        tampered = (
            encoded[:-1]
            + (
                "A"
                if encoded[-1] != "A"
                else "B"
            )
        )

        with self.assertRaises(
            InvalidCursorError
        ):
            decode_message_cursor(tampered)

    def test_cursor_003_unsupported_version_is_rejected(
        self,
    ):
        token = signing.dumps(
            {
                "v": MESSAGE_CURSOR_VERSION + 1,
                "conversation_id": str(
                    uuid.uuid4()
                ),
                "sequence": 1,
                "message_id": str(
                    uuid.uuid4()
                ),
            },
            salt=MESSAGE_CURSOR_SALT,
            serializer=signing.JSONSerializer,
            compress=False,
        )

        with self.assertRaises(
            InvalidCursorError
        ):
            decode_message_cursor(token)

    def test_cursor_004_conversation_mismatch_is_rejected(
        self,
    ):
        encoded = encode_message_cursor(
            conversation_id=uuid.uuid4(),
            sequence=1,
            message_id=uuid.uuid4(),
        )

        with self.assertRaises(
            InvalidCursorError
        ):
            decode_message_cursor(
                encoded,
                expected_conversation_id=uuid.uuid4(),
            )

    def test_inbox_cursor_005_roundtrip(self):
        from django.utils import timezone

        conversation_id = uuid.uuid4()
        sort_at = timezone.now()

        encoded = encode_conversation_cursor(
            has_messages=True,
            sort_at=sort_at,
            conversation_id=conversation_id,
        )

        decoded = decode_conversation_cursor(
            encoded
        )

        self.assertTrue(
            decoded.has_messages
        )
        self.assertEqual(
            decoded.sort_at,
            sort_at,
        )
        self.assertEqual(
            decoded.conversation_id,
            conversation_id,
        )

    def test_inbox_cursor_006_tamper_is_rejected(self):
        from django.utils import timezone

        encoded = encode_conversation_cursor(
            has_messages=False,
            sort_at=timezone.now(),
            conversation_id=uuid.uuid4(),
        )

        tampered = (
            encoded[:-1]
            + (
                "A"
                if encoded[-1] != "A"
                else "B"
            )
        )

        with self.assertRaises(
            InvalidCursorError
        ):
            decode_conversation_cursor(
                tampered
            )

    def test_inbox_cursor_007_unsupported_version_is_rejected(
        self,
    ):
        from django.utils import timezone

        token = signing.dumps(
            {
                "v": (
                    CONVERSATION_CURSOR_VERSION
                    + 1
                ),
                "has_messages": True,
                "sort_at": timezone.now().isoformat(),
                "conversation_id": str(
                    uuid.uuid4()
                ),
            },
            salt=CONVERSATION_CURSOR_SALT,
            serializer=signing.JSONSerializer,
            compress=False,
        )

        with self.assertRaises(
            InvalidCursorError
        ):
            decode_conversation_cursor(
                token
            )
