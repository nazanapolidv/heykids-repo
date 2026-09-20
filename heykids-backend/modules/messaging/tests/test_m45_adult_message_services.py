"""M4.5.17C2: envío/lectura internos. No habilita todavía endpoints."""
import uuid
from unittest.mock import patch

from django.test import TestCase
from django.utils import timezone

from modules.accounts.models import User
from modules.contacts.adult_models import (
    AdultContactRelationship, AdultContactRelationshipStatus, AdultContactRequest,
)
from modules.families.models import (
    Family, FamilyMembership, GuardianRelationship, GuardianRole,
)
from modules.messaging.adult_conversation_services import resolve_child_adult_conversation
from modules.messaging.adult_message_services import (
    read_child_adult_messages, send_child_adult_message,
)
from modules.messaging.exceptions import (
    CommunicationUnavailableError, ConversationNotFoundError,
    IdempotencyConflictError,
)
from modules.messaging.models import ConversationKey, Message
from modules.messaging.supervision_services import (
    get_supervised_message_page,
)

class M45AdultMessageServiceTests(TestCase):
    def setUp(self):
        self.primary = User.objects.create_adult(
            email='m45.c2.primary@example.com', alias='m45.c2.primary',
            password='SecurePassword123!',
        )
        self.secondary = User.objects.create_adult(
            email='m45.c2.secondary@example.com', alias='m45.c2.secondary',
            password='SecurePassword123!',
        )
        self.adult = User.objects.create_adult(
            email='m45.c2.adult@example.com', alias='m45.c2.adult',
            password='SecurePassword123!',
        )
        self.child = User.objects.create_child(alias='m45.c2.child')
        self.outsider = User.objects.create_child(alias='m45.c2.outsider')
        self.family = Family.objects.create(name='M45 C2', created_by=self.primary)
        for user in (self.primary, self.secondary, self.child):
            FamilyMembership.objects.create(family=self.family, user=user)
        self.guardian = GuardianRelationship.objects.create(
            family=self.family, guardian=self.primary, child=self.child,
            role=GuardianRole.PRIMARY, created_by=self.primary,
        )

    def double_guardianship(self):
        GuardianRelationship.objects.create(
            family=self.family, guardian=self.secondary, child=self.child,
            role=GuardianRole.SECONDARY, created_by=self.primary,
        )

    def authorized_adult(self):
        now = timezone.now()
        request = AdultContactRequest.objects.create(
            family=self.family, child=self.child, adult=self.adult,
            requested_by=self.primary, operation='ADD', status='APPROVED',
            adult_decision='ACCEPTED', adult_decided_at=now, resolved_at=now,
        )
        return AdultContactRelationship.objects.create(
            child=self.child, adult=self.adult, source_request=request,
        )

    def resolve(self, adult=None):
        return resolve_child_adult_conversation(
            child=self.child, adult_id=(adult or self.adult).pk,
        ).conversation

    def send(self, conversation, sender=None, body='Hola C2', client_message_id=None):
        return send_child_adult_message(
            conversation_id=conversation.pk, sender=sender or self.child,
            body=body, client_message_id=client_message_id or uuid.uuid4(),
        )

    def test_c2_001_guardian_v2_roundtrip_with_two_senders(self):
        conversation = self.resolve(adult=self.primary)
        child_message = self.send(conversation)
        guardian_message = self.send(conversation, sender=self.primary, body='Hola hijo')
        self.assertEqual(child_message.message.aad_version, 2)
        self.assertEqual(child_message.message.guardian_relationship_id, self.guardian.pk)
        self.assertEqual(guardian_message.message.aad_version, 2)
        self.assertEqual(ConversationKey.objects.filter(conversation=conversation).count(), 1)
        child_view = read_child_adult_messages(conversation_id=conversation.pk, actor=self.child)
        guardian_view = read_child_adult_messages(conversation_id=conversation.pk, actor=self.primary)
        self.assertEqual([v.body for v in child_view], ['Hola C2', 'Hola hijo'])
        self.assertEqual([v.sequence for v in guardian_view], [1, 2])
        self.assertEqual([v.sent_by_me for v in child_view], [True, False])
        self.assertEqual([v.sent_by_me for v in guardian_view], [False, True])
        self.assertIsNone(child_view[1].client_message_id)

    def test_c2_002_authorized_adult_v3_roundtrip(self):
        self.double_guardianship()
        relation = self.authorized_adult()
        conversation = self.resolve()
        first = self.send(conversation)
        second = self.send(conversation, sender=self.adult, body='Hola desde adulto')
        self.assertEqual(first.message.aad_version, 3)
        self.assertEqual(first.message.adult_contact_relationship_id, relation.pk)
        self.assertEqual(second.message.aad_version, 3)
        self.assertEqual([m.body for m in read_child_adult_messages(
            conversation_id=conversation.pk, actor=self.adult,
        )], ['Hola C2', 'Hola desde adulto'])

    def test_c2_003_replay_does_not_duplicate_or_dispatch(self):
        conversation = self.resolve(adult=self.primary)
        identifier = uuid.uuid4()
        first = self.send(conversation, client_message_id=identifier)
        with patch('modules.messaging.adult_message_services.dispatch_message_created') as dispatch:
            replay = self.send(conversation, client_message_id=identifier)
        self.assertFalse(replay.created)
        self.assertEqual(first.message.pk, replay.message.pk)
        self.assertEqual(Message.objects.filter(conversation=conversation).count(), 1)
        conversation.refresh_from_db()
        self.assertEqual(conversation.next_message_sequence, 2)
        dispatch.assert_not_called()

    def test_c2_004_reused_uuid_with_different_body_conflicts(self):
        conversation = self.resolve(adult=self.primary)
        identifier = uuid.uuid4()
        self.send(conversation, client_message_id=identifier)
        with self.assertRaises(IdempotencyConflictError):
            self.send(conversation, client_message_id=identifier, body='Otro mensaje')
        self.assertEqual(Message.objects.count(), 1)

    def test_c2_005_suspension_blocks_send_and_adult_read_but_child_keeps_history(self):
        self.double_guardianship()
        relation = self.authorized_adult()
        conversation = self.resolve()
        original = self.send(conversation)
        AdultContactRelationship.objects.filter(pk=relation.pk).update(
            status=AdultContactRelationshipStatus.SUSPENDED,
        )
        with self.assertRaises(CommunicationUnavailableError):
            self.send(conversation, client_message_id=uuid.uuid4())
        with self.assertRaises(CommunicationUnavailableError):
            read_child_adult_messages(conversation_id=conversation.pk, actor=self.adult)
        with self.assertRaises(CommunicationUnavailableError):
            self.send(conversation, sender=self.adult, client_message_id=uuid.uuid4())
        history = read_child_adult_messages(conversation_id=conversation.pk, actor=self.child)
        self.assertEqual(len(history), 1)
        self.assertEqual(history[0].id, original.message.pk)
        self.assertEqual(Message.objects.count(), 1)

    def test_c2_006_same_conversation_preserves_v3_and_v2_history(self):
        self.double_guardianship()
        self.authorized_adult()
        conversation = self.resolve()
        first = self.send(conversation, body='Antes de la tutela')
        FamilyMembership.objects.create(family=self.family, user=self.adult)
        relationship = GuardianRelationship.objects.create(
            family=self.family, guardian=self.adult, child=self.child,
            role=GuardianRole.SECONDARY, created_by=self.primary,
        )
        second = self.send(conversation, body='Después de la tutela')
        self.assertEqual(first.message.aad_version, 3)
        self.assertEqual(second.message.aad_version, 2)
        self.assertEqual(second.message.guardian_relationship_id, relationship.pk)
        self.assertEqual([v.body for v in read_child_adult_messages(
            conversation_id=conversation.pk, actor=self.child,
        )], ['Antes de la tutela', 'Después de la tutela'])

    def test_c2_007_outsider_cannot_read_or_send(self):
        conversation = self.resolve(adult=self.primary)
        self.send(conversation)
        with self.assertRaises(ConversationNotFoundError):
            read_child_adult_messages(conversation_id=conversation.pk, actor=self.outsider)
        with self.assertRaises(ConversationNotFoundError):
            self.send(conversation, sender=self.outsider)

    def test_c2_008_replay_requires_current_permission_for_adult(self):
        self.double_guardianship()
        relation = self.authorized_adult()
        conversation = self.resolve()
        identifier = uuid.uuid4()
        first = self.send(conversation, sender=self.adult, client_message_id=identifier)
        AdultContactRelationship.objects.filter(pk=relation.pk).update(
            status=AdultContactRelationshipStatus.SUSPENDED,
        )
        with self.assertRaises(CommunicationUnavailableError):
            self.send(conversation, sender=self.adult, client_message_id=identifier)
        self.assertEqual(Message.objects.count(), 1)
        self.assertEqual(Message.objects.get().pk, first.message.pk)


    def test_m45_supervision_decrypts_authorized_adult_aad_v3(self):
        """Un tutor vigente puede supervisar mensajes de un adulto autorizado."""

        self.double_guardianship()

        relation = self.authorized_adult()

        conversation = self.resolve()

        first = self.send(
            conversation,
            sender=self.child,
            body="Mensaje del menor AAD v3",
        )

        second = self.send(
            conversation,
            sender=self.adult,
            body="Respuesta del adulto AAD v3",
        )

        self.assertEqual(
            first.message.aad_version,
            3,
        )

        self.assertEqual(
            second.message.aad_version,
            3,
        )

        self.assertEqual(
            first.message.adult_contact_relationship_id,
            relation.pk,
        )

        page = get_supervised_message_page(
            guardian=self.primary,
            child_id=self.child.pk,
            conversation_id=conversation.pk,
        )

        self.assertEqual(
            [
                item.message.body
                for item in page.results
            ],
            [
                "Mensaje del menor AAD v3",
                "Respuesta del adulto AAD v3",
            ],
        )

        self.assertEqual(
            [
                item.message.sender_id
                for item in page.results
            ],
            [
                self.child.pk,
                self.adult.pk,
            ],
        )