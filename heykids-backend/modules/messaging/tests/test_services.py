import uuid
from unittest.mock import patch
from datetime import timedelta

from django.test import TestCase
from django.utils import timezone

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
    GuardianGraceStatus,
    GuardianReplacementGrace,
    MembershipStatus,
    RelationshipStatus,
)
from modules.messaging.crypto import (
    EnvKeyProvider,
    decrypt_message,
    unwrap_dek,
)
from modules.messaging.exceptions import (
    CommunicationUnavailableError,
    IdempotencyConflictError,
    MessagingStateError,
)
from modules.messaging.models import (
    Conversation,
    ConversationKey,
    ConversationKeyStatus,
    Message,
)
from modules.messaging.services import (
    resolve_conversation,
    send_message,
)
from modules.messaging.read_services import (
    get_conversation_for_child,
    get_message_page_for_child,
    get_realtime_message_for_child,
)

class MessagingServiceTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.primary_a = User.objects.create_adult(
            email="m4-service-primary-a@example.com",
            alias="m4.service.primary.a",
            password="SecurePassword123!",
        )
        cls.primary_b = User.objects.create_adult(
            email="m4-service-primary-b@example.com",
            alias="m4.service.primary.b",
            password="SecurePassword123!",
        )

        cls.child_a = User.objects.create_child(
            alias="m4.service.child.a",
        )
        cls.child_b = User.objects.create_child(
            alias="m4.service.child.b",
        )

        cls.family_a = Family.objects.create(
            name="M4 Service Family A",
            created_by=cls.primary_a,
        )
        cls.family_b = Family.objects.create(
            name="M4 Service Family B",
            created_by=cls.primary_b,
        )

        # M4.5 — Tutores secundarios de los menores participantes.

        cls.secondary_a = User.objects.create_adult(
            email="m4-service-secondary-a@example.com",
            alias="m4.service.secondary.a",
            password="SecurePassword123!",
        )

        cls.secondary_b = User.objects.create_adult(
            email="m4-service-secondary-b@example.com",
            alias="m4.service.secondary.b",
            password="SecurePassword123!",
        )

        # Cada menor mantiene su PRIMARY original y recibe
        # un SECONDARY diferente, ambos miembros activos
        # de la misma familia.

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


        contact_request = create_contact_request_by_alias(
            requester=cls.child_a,
            alias=cls.child_b.alias,
        )

        approval_a = ContactApproval.objects.get(
            contact_request=contact_request,
            child=cls.child_a,
        )
        approval_b = ContactApproval.objects.get(
            contact_request=contact_request,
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
            source_request=contact_request,
        )

    def setUp(self):
        self.provider = EnvKeyProvider()

    def _resolve_result(self):
        return resolve_conversation(
            child=self.child_a,
            relationship_id=self.relationship.pk,
        )

    def _resolve(self):
        return self._resolve_result().conversation

    def _send(
        self,
        *,
        conversation,
        body="Hola desde M4",
        client_message_id=None,
        sender=None,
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

    def _decrypt_message(self, message):
        message.refresh_from_db()

        key = ConversationKey.objects.get(
            pk=message.conversation_key_id,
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

        return decrypt_message(
            ciphertext=bytes(message.ciphertext),
            nonce=bytes(message.nonce),
            dek=dek,
            message_id=message.pk,
            conversation_id=message.conversation_id,
            sender_id=message.sender_id,
            authorization_relationship_id=(
                message.authorization_relationship_id
            ),
            client_message_id=message.client_message_id,
            conversation_key_id=message.conversation_key_id,
        )

    def _create_second_relationship(self):
        child_c = User.objects.create_child(
            alias=f"m4.service.child.c.{uuid.uuid4().hex[:8]}",
        )

        FamilyMembership.objects.create(
            family=self.family_a,
            user=child_c,
        )

        GuardianRelationship.objects.create(
            family=self.family_a,
            guardian=self.secondary_a,
            child=child_c,
            role=GuardianRole.SECONDARY,
            created_by=self.primary_a,
        )

        GuardianRelationship.objects.create(
            family=self.family_a,
            guardian=self.primary_a,
            child=child_c,
            role=GuardianRole.PRIMARY,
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

        return child_c, relationship

    def test_service_001_resolve_creates_conversation_without_key(
        self,
    ):
        conversation = self._resolve()

        self.assertEqual(
            Conversation.objects.count(),
            1,
        )
        self.assertEqual(
            conversation.pair_id,
            self.relationship.pair_id,
        )
        self.assertEqual(
            conversation.next_message_sequence,
            1,
        )
        self.assertEqual(
            ConversationKey.objects.count(),
            0,
        )

    def test_service_002_resolve_reuses_conversation_without_key(
        self,
    ):
        first = self._resolve()
        second = self._resolve()

        self.assertEqual(
            first.pk,
            second.pk,
        )
        self.assertEqual(
            Conversation.objects.count(),
            1,
        )
        self.assertEqual(
            ConversationKey.objects.count(),
            0,
        )

    def test_service_003_first_message_materializes_initial_key(
        self,
    ):
        conversation = self._resolve()

        self.assertFalse(
            ConversationKey.objects
            .filter(conversation=conversation)
            .exists()
        )

        result = self._send(
            conversation=conversation,
        )

        self.assertTrue(result.created)
        self.assertEqual(
            result.message.sequence,
            1,
        )

        key = ConversationKey.objects.get(
            conversation=conversation,
        )

        self.assertEqual(
            result.message.conversation_key_id,
            key.pk,
        )
        self.assertEqual(
            key.version,
            1,
        )
        self.assertEqual(
            key.status,
            ConversationKeyStatus.ACTIVE,
        )
        self.assertIsNone(
            key.retired_at
        )
        self.assertEqual(
            key.kek_version,
            self.provider.current_version,
        )
        self.assertEqual(
            len(bytes(key.wrap_nonce)),
            12,
        )
        self.assertEqual(
            len(bytes(key.wrapped_dek)),
            48,
        )

        conversation.refresh_from_db()

        self.assertEqual(
            conversation.next_message_sequence,
            2,
        )

    def test_service_004_sequences_are_contiguous(self):
        conversation = self._resolve()

        first = self._send(
            conversation=conversation,
            body="Primero",
        )
        second = self._send(
            conversation=conversation,
            body="Segundo",
        )
        third = self._send(
            conversation=conversation,
            body="Tercero",
        )

        self.assertEqual(
            [
                first.message.sequence,
                second.message.sequence,
                third.message.sequence,
            ],
            [1, 2, 3],
        )

        conversation.refresh_from_db()

        self.assertEqual(
            conversation.next_message_sequence,
            4,
        )

    def test_service_005_message_persists_ciphertext_and_decrypts(
        self,
    ):
        conversation = self._resolve()
        body = "Mensaje secreto M4 🔐"

        result = self._send(
            conversation=conversation,
            body=body,
        )

        message = Message.objects.get(
            pk=result.message.pk,
        )

        self.assertNotEqual(
            bytes(message.ciphertext),
            body.encode("utf-8"),
        )
        self.assertEqual(
            len(bytes(message.nonce)),
            12,
        )
        self.assertEqual(
            self._decrypt_message(message),
            body,
        )

    def test_service_006_message_preserves_exact_authorization_relationship(
        self,
    ):
        conversation = self._resolve()

        result = self._send(
            conversation=conversation,
        )

        self.assertEqual(
            result.message.authorization_relationship_id,
            self.relationship.pk,
        )

    def test_service_007_identical_retry_returns_same_message(
        self,
    ):
        conversation = self._resolve()
        client_id = uuid.uuid4()

        first = self._send(
            conversation=conversation,
            body="Mensaje idempotente",
            client_message_id=client_id,
        )

        second = self._send(
            conversation=conversation,
            body="Mensaje idempotente",
            client_message_id=client_id,
        )

        self.assertTrue(first.created)
        self.assertFalse(second.created)
        self.assertEqual(
            first.message.pk,
            second.message.pk,
        )
        self.assertEqual(
            Message.objects.count(),
            1,
        )

        conversation.refresh_from_db()

        self.assertEqual(
            conversation.next_message_sequence,
            2,
        )

    def test_service_008_idempotency_compares_normalized_body(
        self,
    ):
        conversation = self._resolve()
        client_id = uuid.uuid4()

        first = self._send(
            conversation=conversation,
            body="Cafe\u0301\r\nlínea 2",
            client_message_id=client_id,
        )

        second = self._send(
            conversation=conversation,
            body="Café\nlínea 2",
            client_message_id=client_id,
        )

        self.assertTrue(first.created)
        self.assertFalse(second.created)
        self.assertEqual(
            first.message.pk,
            second.message.pk,
        )
        self.assertEqual(
            self._decrypt_message(first.message),
            "Café\nlínea 2",
        )

    def test_service_009_same_client_id_with_different_body_conflicts(
        self,
    ):
        conversation = self._resolve()
        client_id = uuid.uuid4()

        first = self._send(
            conversation=conversation,
            body="Original",
            client_message_id=client_id,
        )

        with self.assertRaises(
            IdempotencyConflictError
        ):
            self._send(
                conversation=conversation,
                body="Distinto",
                client_message_id=client_id,
            )

        self.assertEqual(
            Message.objects.count(),
            1,
        )

        conversation.refresh_from_db()

        self.assertEqual(
            conversation.next_message_sequence,
            2,
        )
        self.assertEqual(first.message.sequence, 1)

    def test_service_010_same_client_id_on_other_target_conflicts(
        self,
    ):
        first_conversation = self._resolve()

        child_c, relationship = (
            self._create_second_relationship()
        )

        second_conversation = resolve_conversation(
            child=self.child_a,
            relationship_id=relationship.pk,
        ).conversation

        client_id = uuid.uuid4()

        self._send(
            conversation=first_conversation,
            body="Mismo identificador",
            client_message_id=client_id,
        )

        with self.assertRaises(
            IdempotencyConflictError
        ):
            self._send(
                conversation=second_conversation,
                body="Mismo identificador",
                client_message_id=client_id,
            )

        self.assertEqual(
            Message.objects.filter(
                sender=self.child_a,
                client_message_id=client_id,
            ).count(),
            1,
        )

    def test_service_011_revocation_blocks_new_message(self):
        conversation = self._resolve()

        revoke_contact_relationship(
            guardian=self.primary_a,
            relationship_id=self.relationship.pk,
        )

        with self.assertRaises(
            CommunicationUnavailableError
        ):
            self._send(
                conversation=conversation,
                body="No debe enviarse",
            )

        self.assertEqual(
            Message.objects.count(),
            0,
        )

        conversation.refresh_from_db()

        self.assertEqual(
            conversation.next_message_sequence,
            1,
        )

    def test_service_012_retry_survives_later_revocation(self):
        conversation = self._resolve()
        client_id = uuid.uuid4()

        first = self._send(
            conversation=conversation,
            body="Ya confirmado",
            client_message_id=client_id,
        )

        revoke_contact_relationship(
            guardian=self.primary_a,
            relationship_id=self.relationship.pk,
        )

        replay = self._send(
            conversation=conversation,
            body="Ya confirmado",
            client_message_id=client_id,
        )

        self.assertFalse(replay.created)
        self.assertEqual(
            replay.message.pk,
            first.message.pk,
        )
        self.assertEqual(
            Message.objects.count(),
            1,
        )

        conversation.refresh_from_db()

        self.assertEqual(
            conversation.next_message_sequence,
            2,
        )

    def test_service_013_revoked_retry_with_changed_body_conflicts(
        self,
    ):
        conversation = self._resolve()
        client_id = uuid.uuid4()

        self._send(
            conversation=conversation,
            body="Original",
            client_message_id=client_id,
        )

        revoke_contact_relationship(
            guardian=self.primary_a,
            relationship_id=self.relationship.pk,
        )

        with self.assertRaises(
            IdempotencyConflictError
        ):
            self._send(
                conversation=conversation,
                body="Modificado",
                client_message_id=client_id,
            )

        self.assertEqual(
            Message.objects.count(),
            1,
        )

    def test_service_014_transaction_rollback_does_not_consume_sequence(
        self,
    ):
        conversation = self._resolve()

        original_save = Conversation.save

        def fail_after_message_insert(instance, *args, **kwargs):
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
            with self.assertRaises(RuntimeError):
                self._send(
                    conversation=conversation,
                    body="Debe hacer rollback",
                )

        conversation.refresh_from_db()

        self.assertEqual(
            conversation.next_message_sequence,
            1,
        )
        self.assertEqual(
            Message.objects.count(),
            0,
        )

    def test_service_015_historical_message_survives_relationship_revocation(
        self,
    ):
        conversation = self._resolve()

        result = self._send(
            conversation=conversation,
            body="Histórico",
        )

        revoke_contact_relationship(
            guardian=self.primary_a,
            relationship_id=self.relationship.pk,
        )

        result.message.refresh_from_db()
        self.relationship.refresh_from_db()

        self.assertEqual(
            result.message.authorization_relationship_id,
            self.relationship.pk,
        )
        self.assertEqual(
            self._decrypt_message(result.message),
            "Histórico",
        )

    def test_service_016_block_blocks_new_message(self):
        conversation = self._resolve()

        block_contact(
            blocker=self.child_a,
            relationship_id=self.relationship.pk,
        )

        with self.assertRaises(
            CommunicationUnavailableError
        ):
            self._send(
                conversation=conversation,
                body="No debe enviarse tras bloqueo",
            )

        self.assertEqual(
            Message.objects.count(),
            0,
        )

        conversation.refresh_from_db()

        self.assertEqual(
            conversation.next_message_sequence,
            1,
        )

    def test_service_017_retry_survives_later_block(self):
        conversation = self._resolve()
        client_id = uuid.uuid4()

        first = self._send(
            conversation=conversation,
            body="Confirmado antes del bloqueo",
            client_message_id=client_id,
        )

        block_contact(
            blocker=self.child_a,
            relationship_id=self.relationship.pk,
        )

        replay = self._send(
            conversation=conversation,
            body="Confirmado antes del bloqueo",
            client_message_id=client_id,
        )

        self.assertFalse(replay.created)
        self.assertEqual(
            replay.message.pk,
            first.message.pk,
        )
        self.assertEqual(
            Message.objects.count(),
            1,
        )

        conversation.refresh_from_db()

        self.assertEqual(
            conversation.next_message_sequence,
            2,
        )


    def test_service_018_resolve_reports_created_then_existing(
        self,
    ):
        first = self._resolve_result()
        second = self._resolve_result()

        self.assertTrue(first.created)
        self.assertFalse(second.created)

        self.assertEqual(
            first.conversation.pk,
            second.conversation.pk,
        )

    def test_service_019_existing_conversation_resolves_after_revocation(
        self,
    ):
        first = self._resolve_result()

        revoke_contact_relationship(
            guardian=self.primary_a,
            relationship_id=self.relationship.pk,
        )

        second = self._resolve_result()

        self.assertFalse(second.created)
        self.assertEqual(
            second.conversation.pk,
            first.conversation.pk,
        )

    def test_service_020_revoked_relationship_without_conversation_conflicts(
        self,
    ):
        _, relationship = (
            self._create_second_relationship()
        )

        revoke_contact_relationship(
            guardian=self.primary_a,
            relationship_id=relationship.pk,
        )

        with self.assertRaises(
            CommunicationUnavailableError
        ):
            resolve_conversation(
                child=self.child_a,
                relationship_id=relationship.pk,
            )

    def test_service_021_historical_keys_without_active_fail_closed(
        self,
    ):
        conversation = self._resolve()

        first = self._send(
            conversation=conversation,
            body="Mensaje histórico",
        )

        key = ConversationKey.objects.get(
            pk=first.message.conversation_key_id,
        )

        key.status = ConversationKeyStatus.RETIRED
        key.retired_at = timezone.now()
        key.save(
            update_fields=[
                "status",
                "retired_at",
            ]
        )

        conversation.refresh_from_db()

        self.assertEqual(
            conversation.next_message_sequence,
            2,
        )

        with self.assertRaises(MessagingStateError):
            self._send(
                conversation=conversation,
                body="No debe crear una nueva key",
            )

        conversation.refresh_from_db()

        self.assertEqual(
            ConversationKey.objects
            .filter(conversation=conversation)
            .count(),
            1,
        )
        self.assertEqual(
            ConversationKey.objects
            .filter(
                conversation=conversation,
                status=ConversationKeyStatus.ACTIVE,
            )
            .count(),
            0,
        )
        self.assertEqual(
            Message.objects
            .filter(conversation=conversation)
            .count(),
            1,
        )
        self.assertEqual(
            conversation.next_message_sequence,
            2,
        )


    def test_m45_cc_001_single_guardian_blocks_new_conversation(self):
        """Un contacto aprobado no reemplaza la elegibilidad familiar."""

        # El menor B pierde su tutor secundario.
        # Su PRIMARY y la relación de Contacts permanecen vigentes.
        FamilyMembership.objects.filter(
            family=self.family_b,
            user=self.secondary_b,
        ).update(
            status=MembershipStatus.REMOVED,
        )

        with self.assertRaises(CommunicationUnavailableError):
            self._resolve()

        # La autorización fallida no crea una conversación histórica.
        self.assertEqual(
            Conversation.objects.count(),
            0,
        )

        self.assertTrue(
            ContactRelationship.objects.filter(
                pk=self.relationship.pk,
            ).exists()
        )


    def test_m45_cc_002_loss_of_eligibility_blocks_send_and_realtime(self):
        """La pérdida de elegibilidad bloquea nuevos envíos y entregas."""

        conversation = self._resolve()

        identifier = uuid.uuid4()

        first = self._send(
            conversation=conversation,
            body="Mensaje anterior a la pérdida de tutela",
            client_message_id=identifier,
        )

        self.assertTrue(first.created)

        # El menor B pierde su elegibilidad familiar.
        # No se modifica la autorización histórica del mensaje.
        FamilyMembership.objects.filter(
            family=self.family_b,
            user=self.secondary_b,
        ).update(
            status=MembershipStatus.REMOVED,
        )

        # Un mensaje nuevo debe ser rechazado.
        with self.assertRaises(CommunicationUnavailableError):
            self._send(
                conversation=conversation,
                body="Mensaje nuevo no permitido",
            )

        self.assertEqual(
            Message.objects.filter(
                conversation=conversation,
            ).count(),
            1,
        )

        # El inbox debe informar que la comunicación ya no
        # se encuentra habilitada.
        conversation_view = get_conversation_for_child(
            child=self.child_a,
            conversation_id=conversation.pk,
        )

        self.assertFalse(
            conversation_view.communication_enabled,
        )

        # El mensaje previamente persistido no puede entregarse
        # ahora como evento realtime a ninguno de los participantes.
        for participant in (
            self.child_a,
            self.child_b,
        ):
            item = get_realtime_message_for_child(
                child=participant,
                conversation_id=conversation.pk,
                message_id=first.message.pk,
                key_provider=self.provider,
            )

            self.assertIsNone(item)

        # La pérdida de elegibilidad no elimina el historial.
        history = get_message_page_for_child(
            child=self.child_a,
            conversation_id=conversation.pk,
            key_provider=self.provider,
        )

        self.assertEqual(
            [
                item.message.body
                for item in history.results
            ],
            ["Mensaje anterior a la pérdida de tutela"],
        )

        # Un replay idéntico conserva la semántica histórica:
        # devuelve el Message existente sin crear otro.
        replay = self._send(
            conversation=conversation,
            body="Mensaje anterior a la pérdida de tutela",
            client_message_id=identifier,
        )

        self.assertFalse(replay.created)

        self.assertEqual(
            replay.message.pk,
            first.message.pk,
        )

        self.assertEqual(
            Message.objects.filter(
                conversation=conversation,
            ).count(),
            1,
        )


    def test_m45_cc_003_active_grace_allows_communication(self):
        """La gracia extraordinaria vigente mantiene la elegibilidad."""

        conversation = self._resolve()

        now = timezone.now()

        # Revocación del SECONDARY del menor B.
        secondary_relationship = GuardianRelationship.objects.get(
            family=self.family_b,
            child=self.child_b,
            guardian=self.secondary_b,
            role=GuardianRole.SECONDARY,
        )

        GuardianRelationship.objects.filter(
            pk=secondary_relationship.pk,
        ).update(
            status=RelationshipStatus.REVOKED,
            revoked_by=self.primary_b,
            revoked_at=now,
        )

        # Una concesión histórica vigente, de siete días,
        # permite mantener temporalmente la comunicación.
        started_at = now - timedelta(days=1)

        GuardianReplacementGrace.objects.create(
            family=self.family_b,
            child=self.child_b,
            revoked_relationship=secondary_relationship,
            started_at=started_at,
            expires_at=started_at + timedelta(days=7),
            status=GuardianGraceStatus.ACTIVE,
        )

        # La conversación histórica puede seguir utilizándose
        # mientras la gracia se encuentra vigente.
        result = self._send(
            conversation=conversation,
            body="Mensaje durante la gracia",
        )

        self.assertTrue(result.created)

        self.assertEqual(
            result.message.sequence,
            1,
        )

        # El estado informativo debe coincidir con la autorización.
        conversation_view = get_conversation_for_child(
            child=self.child_a,
            conversation_id=conversation.pk,
        )

        self.assertTrue(
            conversation_view.communication_enabled,
        )

        # La entrega realtime también debe continuar permitida.
        item = get_realtime_message_for_child(
            child=self.child_b,
            conversation_id=conversation.pk,
            message_id=result.message.pk,
            key_provider=self.provider,
        )

        self.assertIsNotNone(item)

        self.assertEqual(
            item.message.body,
            "Mensaje durante la gracia",
        )


    def test_m45_cc_004_expired_grace_blocks_new_communication(self):
        """La gracia vencida suspende nuevos envíos y entregas realtime."""

        conversation = self._resolve()

        first = self._send(
            conversation=conversation,
            body="Mensaje anterior al vencimiento",
        )

        now = timezone.now()

        secondary_relationship = GuardianRelationship.objects.get(
            family=self.family_b,
            child=self.child_b,
            guardian=self.secondary_b,
            role=GuardianRole.SECONDARY,
        )

        GuardianRelationship.objects.filter(
            pk=secondary_relationship.pk,
        ).update(
            status=RelationshipStatus.REVOKED,
            revoked_by=self.primary_b,
            revoked_at=now,
        )

        # La concesión sigue registrada como ACTIVE,
        # pero su intervalo temporal ya terminó.
        #
        # El permiso no debe depender únicamente del estado
        # persistido de la gracia: también debe validar expires_at.
        expires_at = now - timedelta(seconds=1)

        GuardianReplacementGrace.objects.create(
            family=self.family_b,
            child=self.child_b,
            revoked_relationship=secondary_relationship,
            started_at=expires_at - timedelta(days=7),
            expires_at=expires_at,
            status=GuardianGraceStatus.ACTIVE,
        )

        with self.assertRaises(CommunicationUnavailableError):
            self._send(
                conversation=conversation,
                body="Mensaje posterior al vencimiento",
            )

        conversation_view = get_conversation_for_child(
            child=self.child_a,
            conversation_id=conversation.pk,
        )

        self.assertFalse(
            conversation_view.communication_enabled,
        )

        item = get_realtime_message_for_child(
            child=self.child_b,
            conversation_id=conversation.pk,
            message_id=first.message.pk,
            key_provider=self.provider,
        )

        self.assertIsNone(item)

        # Un evento no entregable sigue siendo un mensaje histórico.
        history = get_message_page_for_child(
            child=self.child_b,
            conversation_id=conversation.pk,
            key_provider=self.provider,
        )

        self.assertEqual(
            [
                item.message.body
                for item in history.results
            ],
            ["Mensaje anterior al vencimiento"],
        )

        self.assertEqual(
            Message.objects.filter(
                conversation=conversation,
            ).count(),
            1,
        )