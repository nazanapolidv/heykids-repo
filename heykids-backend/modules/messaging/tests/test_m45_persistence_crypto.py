import json
import uuid

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.test import TestCase
from django.utils import timezone

from modules.accounts.models import User
from modules.contacts.adult_models import (
    AdultContactRelationship,
    AdultContactRequest,
)
from modules.contacts.models import ContactPair, ContactRelationship
from modules.families.models import Family, FamilyMembership, GuardianRelationship, GuardianRole
from modules.messaging.crypto import (
    CryptoIntegrityError,
    build_message_aad,
    build_message_aad_v2,
    build_message_aad_v3,
    decrypt_message_for_authorization,
    encrypt_message_for_authorization,
    generate_dek,
)
from modules.messaging.models import Conversation, ConversationType, Message


class M45PersistenceCryptoTests(TestCase):
    def setUp(self):
        self.primary = User.objects.create_adult(
            email="m45.17b.primary@example.com", alias="m45.17b.primary",
            password="TestPassword123!",
        )
        self.adult = User.objects.create_adult(
            email="m45.17b.adult@example.com", alias="m45.17b.adult",
            password="TestPassword123!",
        )
        self.child = User.objects.create_child(alias="m45.17b.child")
        self.other_child = User.objects.create_child(alias="m45.17b.other")
        self.family = Family.objects.create(name="M45 17B", created_by=self.primary)
        FamilyMembership.objects.create(family=self.family, user=self.primary)
        FamilyMembership.objects.create(family=self.family, user=self.child)
        self.guardian = GuardianRelationship.objects.create(
            family=self.family, guardian=self.primary, child=self.child,
            role=GuardianRole.PRIMARY, created_by=self.primary,
        )
        now = timezone.now()
        req = AdultContactRequest.objects.create(
            family=self.family, child=self.child, adult=self.adult,
            requested_by=self.primary, operation="ADD", status="APPROVED",
            adult_decision="ACCEPTED", adult_decided_at=now, resolved_at=now,
        )
        self.adult_rel = AdultContactRelationship.objects.create(
            child=self.child, adult=self.adult, source_request=req,
        )

    def test_m45_pc_001_child_adult_conversation_is_unique(self):
        first = Conversation.objects.create(
            conversation_type=ConversationType.CHILD_ADULT,
            child=self.child, adult=self.adult,
        )
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Conversation.objects.create(
                    conversation_type=ConversationType.CHILD_ADULT,
                    child=self.child, adult=self.adult,
                )
        self.assertTrue(Conversation.objects.filter(pk=first.pk).exists())

    def test_m45_pc_002_child_adult_shape_rejects_contact_pair(self):
        a, b = sorted([self.child, self.other_child], key=lambda u: u.pk)
        pair = ContactPair.objects.create(child_a=a, child_b=b)
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Conversation.objects.create(
                    conversation_type=ConversationType.CHILD_ADULT,
                    pair=pair, child=self.child, adult=self.adult,
                )

    def test_m45_pc_003_legacy_child_child_shape_remains_valid(self):
        a, b = sorted([self.child, self.other_child], key=lambda u: u.pk)
        pair = ContactPair.objects.create(child_a=a, child_b=b)
        conversation = Conversation.objects.create(pair=pair)
        self.assertEqual(conversation.conversation_type, ConversationType.CHILD_CHILD)
        self.assertIsNone(conversation.child_id)
        self.assertIsNone(conversation.adult_id)

    def test_m45_pc_004_model_validation_rejects_wrong_adult_type(self):
        conversation = Conversation(
            conversation_type=ConversationType.CHILD_ADULT,
            child=self.child, adult=self.other_child,
        )
        with self.assertRaises(ValidationError):
            conversation.full_clean()

    def test_m45_pc_005_v1_aad_contract_is_unchanged(self):
        ids = {name: uuid.uuid4() for name in [
            "message_id", "conversation_id", "sender_id",
            "authorization_relationship_id", "client_message_id",
            "conversation_key_id",
        ]}
        payload = json.loads(build_message_aad(**ids).decode("ascii"))
        self.assertEqual(payload["domain"], "heykids:messaging:message:v1")
        self.assertEqual(set(payload), {
            "authorization_relationship_id", "client_message_id",
            "conversation_id", "conversation_key_id", "domain",
            "message_id", "sender_id",
        })

    def test_m45_pc_006_v2_aad_contract(self):
        ids = {name: uuid.uuid4() for name in [
            "message_id", "conversation_id", "sender_id",
            "guardian_relationship_id", "client_message_id",
            "conversation_key_id",
        ]}
        payload = json.loads(build_message_aad_v2(**ids).decode("ascii"))
        self.assertEqual(payload["domain"], "heykids:messaging:message:v2")
        self.assertEqual(payload["conversation_type"], "CHILD_GUARDIAN")
        self.assertEqual(payload["authorization_type"], "GUARDIAN_RELATIONSHIP")
        self.assertEqual(payload["guardian_relationship_id"], str(ids["guardian_relationship_id"]))

    def test_m45_pc_007_v3_aad_contract(self):
        ids = {name: uuid.uuid4() for name in [
            "message_id", "conversation_id", "sender_id",
            "adult_contact_relationship_id", "client_message_id",
            "conversation_key_id",
        ]}
        payload = json.loads(build_message_aad_v3(**ids).decode("ascii"))
        self.assertEqual(payload["domain"], "heykids:messaging:message:v3")
        self.assertEqual(payload["conversation_type"], "CHILD_AUTHORIZED_ADULT")
        self.assertEqual(payload["authorization_type"], "ADULT_CONTACT_RELATIONSHIP")
        self.assertEqual(payload["adult_contact_relationship_id"], str(ids["adult_contact_relationship_id"]))

    def _roundtrip(self, *, version, relationship_kw):
        ids = dict(
            message_id=uuid.uuid4(), conversation_id=uuid.uuid4(),
            sender_id=uuid.uuid4(), client_message_id=uuid.uuid4(),
            conversation_key_id=uuid.uuid4(),
        )
        dek = generate_dek()
        encrypted = encrypt_message_for_authorization(
            plaintext="mensaje M4.5", dek=dek, aad_version=version,
            **ids, **relationship_kw,
        )
        plaintext = decrypt_message_for_authorization(
            ciphertext=encrypted.ciphertext, nonce=encrypted.nonce,
            dek=dek, aad_version=version, **ids, **relationship_kw,
        )
        self.assertEqual(plaintext, "mensaje M4.5")
        return encrypted, dek, ids

    def test_m45_pc_008_v2_roundtrip(self):
        self._roundtrip(version=2, relationship_kw={"guardian_relationship_id": self.guardian.pk})

    def test_m45_pc_009_v3_roundtrip(self):
        self._roundtrip(version=3, relationship_kw={"adult_contact_relationship_id": self.adult_rel.pk})

    def test_m45_pc_010_cross_version_decrypt_fails_closed(self):
        encrypted, dek, ids = self._roundtrip(
            version=2, relationship_kw={"guardian_relationship_id": self.guardian.pk},
        )
        with self.assertRaises(CryptoIntegrityError):
            decrypt_message_for_authorization(
                ciphertext=encrypted.ciphertext, nonce=encrypted.nonce,
                dek=dek, aad_version=3, **ids,
                adult_contact_relationship_id=self.adult_rel.pk,
            )

    def test_m45_pc_011_message_model_requires_matching_aad_source(self):
        conversation = Conversation.objects.create(
            conversation_type=ConversationType.CHILD_ADULT,
            child=self.child, adult=self.adult,
        )
        message = Message(
            conversation=conversation, sequence=1, sender=self.child,
            aad_version=2, adult_contact_relationship=self.adult_rel,
            client_message_id=uuid.uuid4(), ciphertext=b"x" * 16,
            nonce=b"x" * 12,
        )
        with self.assertRaises(ValidationError):
            message.full_clean(exclude=["conversation_key"])
