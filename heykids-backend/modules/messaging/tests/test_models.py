import uuid

from django.core.exceptions import ValidationError
from django.db import IntegrityError, connection, transaction
from django.db.models.deletion import ProtectedError
from django.test import TestCase
from django.utils import timezone

from modules.accounts.models import User
from modules.contacts.models import (
    ContactApproval,
    ContactApprovalDecision,
    ContactPair,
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
from modules.messaging.models import (
    Conversation,
    ConversationKey,
    ConversationKeyStatus,
    Message,
)


class MessagingModelTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.primary_a = User.objects.create_adult(
            email="m4-model-primary-a@example.com",
            alias="m4.model.primary.a",
            password="SecurePassword123!",
        )
        cls.primary_b = User.objects.create_adult(
            email="m4-model-primary-b@example.com",
            alias="m4.model.primary.b",
            password="SecurePassword123!",
        )

        cls.child_a = User.objects.create_child(
            alias="m4.model.child.a",
        )
        cls.child_b = User.objects.create_child(
            alias="m4.model.child.b",
        )

        cls.family_a = Family.objects.create(
            name="M4 Model Family A",
            created_by=cls.primary_a,
        )
        cls.family_b = Family.objects.create(
            name="M4 Model Family B",
            created_by=cls.primary_b,
        )

        for family, guardian, child in (
            (
                cls.family_a,
                cls.primary_a,
                cls.child_a,
            ),
            (
                cls.family_b,
                cls.primary_b,
                cls.child_b,
            ),
        ):
            FamilyMembership.objects.create(
                family=family,
                user=guardian,
            )
            FamilyMembership.objects.create(
                family=family,
                user=child,
            )

            GuardianRelationship.objects.create(
                family=family,
                guardian=guardian,
                child=child,
                role=GuardianRole.PRIMARY,
                created_by=guardian,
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
        cls.pair = cls.relationship.pair

    def _create_conversation(self):
        return Conversation.objects.create(
            pair=self.pair,
        )

    def _create_key(
        self,
        *,
        conversation,
        version=1,
        status=ConversationKeyStatus.ACTIVE,
        retired_at=None,
    ):
        return ConversationKey.objects.create(
            conversation=conversation,
            version=version,
            wrapped_dek=b"wrapped-dek-test",
            wrap_nonce=b"012345678901",
            kek_version="test-kek-v1",
            status=status,
            retired_at=retired_at,
        )

    def _create_message(
        self,
        *,
        conversation,
        conversation_key,
        sender=None,
        relationship=None,
        sequence=1,
        client_message_id=None,
    ):
        return Message.objects.create(
            conversation=conversation,
            sequence=sequence,
            sender=sender or self.child_a,
            authorization_relationship=(
                relationship or self.relationship
            ),
            client_message_id=(
                client_message_id or uuid.uuid4()
            ),
            conversation_key=conversation_key,
            ciphertext=b"ciphertext-test",
            nonce=b"012345678901",
        )

    def _create_other_relationship(self):
        """
        Crea una segunda relación autorizada CHILD_A ↔ CHILD_C
        para probar aislamiento de scope entre conversaciones.
        """

        child_c = User.objects.create_child(
            alias=f"m4.model.child.c.{uuid.uuid4().hex[:8]}",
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

        contact_request = create_contact_request_by_alias(
            requester=self.child_a,
            alias=child_c.alias,
        )

        approval_a = ContactApproval.objects.get(
            contact_request=contact_request,
            child=self.child_a,
        )
        approval_c = ContactApproval.objects.get(
            contact_request=contact_request,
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

        return ContactRelationship.objects.get(
            source_request=contact_request,
        )

    def test_model_001_one_conversation_per_contact_pair(self):
        self._create_conversation()

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Conversation.objects.create(
                    pair=self.pair,
                )

    def test_model_002_next_message_sequence_must_be_positive(self):
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Conversation.objects.create(
                    pair=self.pair,
                    next_message_sequence=0,
                )

    def test_model_003_only_one_active_key_per_conversation(self):
        conversation = self._create_conversation()

        self._create_key(
            conversation=conversation,
            version=1,
        )

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                self._create_key(
                    conversation=conversation,
                    version=2,
                )

    def test_model_004_key_version_is_unique_per_conversation(self):
        conversation = self._create_conversation()

        self._create_key(
            conversation=conversation,
            version=1,
            status=ConversationKeyStatus.RETIRED,
            retired_at=timezone.now(),
        )

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                self._create_key(
                    conversation=conversation,
                    version=1,
                    status=ConversationKeyStatus.RETIRED,
                    retired_at=timezone.now(),
                )

    def test_model_005_message_sequence_is_unique_per_conversation(self):
        conversation = self._create_conversation()
        key = self._create_key(
            conversation=conversation,
        )

        self._create_message(
            conversation=conversation,
            conversation_key=key,
            sequence=1,
        )

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                self._create_message(
                    conversation=conversation,
                    conversation_key=key,
                    sequence=1,
                )

    def test_model_006_sender_client_message_id_is_unique(self):
        conversation = self._create_conversation()
        key = self._create_key(
            conversation=conversation,
        )
        client_message_id = uuid.uuid4()

        self._create_message(
            conversation=conversation,
            conversation_key=key,
            client_message_id=client_message_id,
        )

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                self._create_message(
                    conversation=conversation,
                    conversation_key=key,
                    sequence=2,
                    client_message_id=client_message_id,
                )

    def test_model_007_authorization_relationship_is_required(self):
        conversation = self._create_conversation()
        key = self._create_key(
            conversation=conversation,
        )

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Message.objects.create(
                    conversation=conversation,
                    sequence=1,
                    sender=self.child_a,
                    authorization_relationship=None,
                    client_message_id=uuid.uuid4(),
                    conversation_key=key,
                    ciphertext=b"ciphertext-test",
                    nonce=b"012345678901",
                )

    def test_model_008_conversation_key_is_required(self):
        conversation = self._create_conversation()

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Message.objects.create(
                    conversation=conversation,
                    sequence=1,
                    sender=self.child_a,
                    authorization_relationship=self.relationship,
                    client_message_id=uuid.uuid4(),
                    conversation_key=None,
                    ciphertext=b"ciphertext-test",
                    nonce=b"012345678901",
                )

    def test_model_009_message_sequence_must_be_positive(self):
        conversation = self._create_conversation()
        key = self._create_key(
            conversation=conversation,
        )

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                self._create_message(
                    conversation=conversation,
                    conversation_key=key,
                    sequence=0,
                )

    def test_model_010_message_table_has_no_plaintext_body_column(self):
        with connection.cursor() as cursor:
            description = connection.introspection.get_table_description(
                cursor,
                Message._meta.db_table,
            )

        columns = {
            column.name
            for column in description
        }

        self.assertNotIn("body", columns)
        self.assertNotIn("plaintext", columns)

        field_names = {
            field.name
            for field in Message._meta.get_fields()
        }

        self.assertNotIn("body", field_names)
        self.assertNotIn("plaintext", field_names)

    def test_model_011_retired_key_remains_referenced_by_history(self):
        conversation = self._create_conversation()
        key = self._create_key(
            conversation=conversation,
        )
        message = self._create_message(
            conversation=conversation,
            conversation_key=key,
        )

        key.status = ConversationKeyStatus.RETIRED
        key.retired_at = timezone.now()
        key.full_clean()
        key.save(
            update_fields=[
                "status",
                "retired_at",
            ]
        )

        message.refresh_from_db()

        self.assertEqual(
            message.conversation_key_id,
            key.pk,
        )
        self.assertEqual(
            message.conversation_key.status,
            ConversationKeyStatus.RETIRED,
        )

    def test_model_012_historical_foreign_keys_are_protected(self):
        conversation = self._create_conversation()
        key = self._create_key(
            conversation=conversation,
        )
        self._create_message(
            conversation=conversation,
            conversation_key=key,
        )

        with self.assertRaises(ProtectedError):
            self.relationship.delete()

        with self.assertRaises(ProtectedError):
            key.delete()

        with self.assertRaises(ProtectedError):
            conversation.delete()

    def test_model_013_active_key_requires_null_retired_at(self):
        conversation = self._create_conversation()

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                self._create_key(
                    conversation=conversation,
                    status=ConversationKeyStatus.ACTIVE,
                    retired_at=timezone.now(),
                )

    def test_model_014_retired_key_requires_retired_at(self):
        conversation = self._create_conversation()

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                self._create_key(
                    conversation=conversation,
                    status=ConversationKeyStatus.RETIRED,
                    retired_at=None,
                )

    def test_model_015_message_clean_enforces_cross_entity_scope(self):
        conversation = self._create_conversation()
        key = self._create_key(
            conversation=conversation,
        )

        outsider = User.objects.create_child(
            alias="m4.model.outsider",
        )

        message = Message(
            conversation=conversation,
            sequence=1,
            sender=outsider,
            authorization_relationship=self.relationship,
            client_message_id=uuid.uuid4(),
            conversation_key=key,
            ciphertext=b"ciphertext-test",
            nonce=b"012345678901",
        )

        with self.assertRaises(ValidationError) as context:
            message.full_clean()

        self.assertIn(
            "sender",
            context.exception.message_dict,
        )

    def test_model_016_conversation_key_must_match_conversation(self):
        conversation = self._create_conversation()

        other_relationship = (
            self._create_other_relationship()
        )
        other_conversation = Conversation.objects.create(
            pair=other_relationship.pair,
        )
        other_key = self._create_key(
            conversation=other_conversation,
        )

        message = Message(
            conversation=conversation,
            sequence=1,
            sender=self.child_a,
            authorization_relationship=self.relationship,
            client_message_id=uuid.uuid4(),
            conversation_key=other_key,
            ciphertext=b"ciphertext-test",
            nonce=b"012345678901",
        )

        with self.assertRaises(ValidationError) as context:
            message.full_clean()

        self.assertIn(
            "conversation_key",
            context.exception.message_dict,
        )

    def test_model_017_relationship_must_match_conversation_pair(self):
        conversation = self._create_conversation()
        key = self._create_key(
            conversation=conversation,
        )

        other_relationship = (
            self._create_other_relationship()
        )

        message = Message(
            conversation=conversation,
            sequence=1,
            sender=self.child_a,
            authorization_relationship=other_relationship,
            client_message_id=uuid.uuid4(),
            conversation_key=key,
            ciphertext=b"ciphertext-test",
            nonce=b"012345678901",
        )

        with self.assertRaises(ValidationError) as context:
            message.full_clean()

        self.assertIn(
            "authorization_relationship",
            context.exception.message_dict,
        )
