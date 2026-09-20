import uuid

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import F, Q

from modules.accounts.models import UserType
from modules.contacts.adult_models import AdultContactRelationship
from modules.contacts.models import (
    ContactPair,
    ContactRelationship,
)
from modules.families.models import GuardianRelationship


class ConversationType(models.TextChoices):
    CHILD_CHILD = "CHILD_CHILD", "Menor a menor"
    CHILD_ADULT = "CHILD_ADULT", "Menor a adulto"


class Conversation(models.Model):
    """
    Historial 1:1 asociado de forma estable a un ContactPair.

    La Conversation no representa por sí misma autorización actual
    para comunicarse. Esa decisión continúa perteneciendo a Contacts.
    """

    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False,
    )

    conversation_type = models.CharField(
        max_length=20,
        choices=ConversationType.choices,
        default=ConversationType.CHILD_CHILD,
    )

    # M4 histórico: CHILD_CHILD conserva ContactPair y UUID.
    pair = models.OneToOneField(
        ContactPair,
        on_delete=models.PROTECT,
        related_name="conversation",
        null=True,
        blank=True,
    )

    # M4.5: la identidad física CHILD_ADULT es estable por pareja.
    # No depende de si el permiso actual proviene de tutela o de
    # AdultContactRelationship.
    child = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="messaging_child_conversations",
        null=True,
        blank=True,
    )

    adult = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="messaging_adult_conversations",
        null=True,
        blank=True,
    )

    next_message_sequence = models.PositiveBigIntegerField(
        default=1,
    )

    created_at = models.DateTimeField(
        auto_now_add=True,
    )

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=Q(next_message_sequence__gte=1),
                name="messaging_conv_next_seq_positive",
            ),
            models.CheckConstraint(
                condition=(
                    Q(
                        conversation_type=ConversationType.CHILD_CHILD,
                        pair__isnull=False,
                        child__isnull=True,
                        adult__isnull=True,
                    )
                    | Q(
                        conversation_type=ConversationType.CHILD_ADULT,
                        pair__isnull=True,
                        child__isnull=False,
                        adult__isnull=False,
                    )
                ),
                name="messaging_conv_participant_shape",
            ),
            models.CheckConstraint(
                condition=(
                    Q(conversation_type=ConversationType.CHILD_CHILD)
                    | ~Q(child=F("adult"))
                ),
                name="messaging_conv_child_adult_distinct",
            ),
            models.UniqueConstraint(
                fields=["child", "adult"],
                condition=Q(
                    conversation_type=ConversationType.CHILD_ADULT,
                ),
                name="messaging_conv_child_adult_unique",
            ),
        ]
        indexes = [
            models.Index(
                fields=["conversation_type", "child"],
                name="messaging_conv_type_child_idx",
            ),
            models.Index(
                fields=["conversation_type", "adult"],
                name="messaging_conv_type_adult_idx",
            ),
        ]

    def clean(self):
        super().clean()

        errors = {}

        if self.conversation_type == ConversationType.CHILD_ADULT:
            if (
                self.child_id is not None
                and self.child.user_type != UserType.CHILD
            ):
                errors["child"] = "child debe ser una cuenta CHILD."

            if (
                self.adult_id is not None
                and self.adult.user_type != UserType.ADULT
            ):
                errors["adult"] = "adult debe ser una cuenta ADULT."

        if errors:
            raise ValidationError(errors)

    def __str__(self):
        return f"Conversation {self.pk}"


class ConversationKeyStatus(models.TextChoices):
    ACTIVE = "ACTIVE", "Activa"
    RETIRED = "RETIRED", "Retirada"


class ConversationKey(models.Model):
    """
    Generación de DEK asociada a una Conversation.

    wrapped_dek contiene la DEK protegida por una KEK externa.
    La DEK plaintext nunca se persiste.
    """

    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False,
    )

    conversation = models.ForeignKey(
        Conversation,
        on_delete=models.PROTECT,
        related_name="keys",
    )

    version = models.PositiveIntegerField()

    wrapped_dek = models.BinaryField(
        editable=False,
    )

    wrap_nonce = models.BinaryField(
        editable=False,
    )

    kek_version = models.CharField(
        max_length=64,
    )

    status = models.CharField(
        max_length=10,
        choices=ConversationKeyStatus.choices,
        default=ConversationKeyStatus.ACTIVE,
    )

    created_at = models.DateTimeField(
        auto_now_add=True,
    )

    retired_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=[
                    "conversation",
                    "version",
                ],
                name="messaging_key_conv_version_unique",
            ),
            models.UniqueConstraint(
                fields=["conversation"],
                condition=Q(
                    status=ConversationKeyStatus.ACTIVE,
                ),
                name="messaging_key_active_conv_unique",
            ),
            models.CheckConstraint(
                condition=Q(version__gte=1),
                name="messaging_key_version_positive",
            ),
            models.CheckConstraint(
                condition=(
                    (
                        Q(
                            status=ConversationKeyStatus.ACTIVE,
                        )
                        & Q(retired_at__isnull=True)
                    )
                    |
                    (
                        Q(
                            status=ConversationKeyStatus.RETIRED,
                        )
                        & Q(retired_at__isnull=False)
                    )
                ),
                name="messaging_key_state_consistent",
            ),
        ]

    def __str__(self):
        return (
            f"ConversationKey {self.pk} "
            f"(v{self.version}, {self.status})"
        )


class Message(models.Model):
    """
    Message durable perteneciente a una Conversation.

    El body plaintext no forma parte del modelo persistente.
    ciphertext y nonce contienen exclusivamente el material
    necesario para recuperar el contenido mediante la
    ConversationKey correspondiente.
    """

    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False,
    )

    conversation = models.ForeignKey(
        Conversation,
        on_delete=models.PROTECT,
        related_name="messages",
    )

    sequence = models.PositiveBigIntegerField()

    sender = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="messaging_sent_messages",
    )

    # Fuentes históricas de autorización. Exactamente una debe
    # estar presente y debe coincidir con aad_version.
    authorization_relationship = models.ForeignKey(
        ContactRelationship,
        on_delete=models.PROTECT,
        related_name="messaging_messages",
        null=True,
        blank=True,
    )

    guardian_relationship = models.ForeignKey(
        GuardianRelationship,
        on_delete=models.PROTECT,
        related_name="messaging_messages",
        null=True,
        blank=True,
    )

    adult_contact_relationship = models.ForeignKey(
        AdultContactRelationship,
        on_delete=models.PROTECT,
        related_name="messaging_messages",
        null=True,
        blank=True,
    )

    aad_version = models.PositiveSmallIntegerField(
        default=1,
    )

    client_message_id = models.UUIDField()

    conversation_key = models.ForeignKey(
        ConversationKey,
        on_delete=models.PROTECT,
        related_name="messages",
    )

    ciphertext = models.BinaryField(
        editable=False,
    )

    nonce = models.BinaryField(
        editable=False,
    )

    created_at = models.DateTimeField(
        auto_now_add=True,
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=[
                    "conversation",
                    "sequence",
                ],
                name="messaging_msg_conv_seq_unique",
            ),
            models.UniqueConstraint(
                fields=[
                    "sender",
                    "client_message_id",
                ],
                name="messaging_msg_sender_client_unique",
            ),
            models.CheckConstraint(
                condition=Q(sequence__gte=1),
                name="messaging_msg_sequence_positive",
            ),
            models.CheckConstraint(
                condition=(
                    Q(
                        aad_version=1,
                        authorization_relationship__isnull=False,
                        guardian_relationship__isnull=True,
                        adult_contact_relationship__isnull=True,
                    )
                    | Q(
                        aad_version=2,
                        authorization_relationship__isnull=True,
                        guardian_relationship__isnull=False,
                        adult_contact_relationship__isnull=True,
                    )
                    | Q(
                        aad_version=3,
                        authorization_relationship__isnull=True,
                        guardian_relationship__isnull=True,
                        adult_contact_relationship__isnull=False,
                    )
                ),
                name="messaging_msg_aad_auth_consistent",
            ),
        ]

    def clean(self):
        super().clean()

        errors = {}

        if (
            self.conversation_id is not None
            and self.conversation_key_id is not None
            and self.conversation_key.conversation_id
            != self.conversation_id
        ):
            errors["conversation_key"] = (
                "La ConversationKey debe pertenecer "
                "a la misma Conversation."
            )

        sources = [
            self.authorization_relationship_id,
            self.guardian_relationship_id,
            self.adult_contact_relationship_id,
        ]

        if sum(value is not None for value in sources) != 1:
            errors["authorization_relationship"] = (
                "Message debe conservar exactamente una fuente "
                "histórica de autorización."
            )

        expected_versions = {
            1: self.authorization_relationship_id is not None,
            2: self.guardian_relationship_id is not None,
            3: self.adult_contact_relationship_id is not None,
        }

        if not expected_versions.get(self.aad_version, False):
            errors["aad_version"] = (
                "aad_version no coincide con la fuente histórica "
                "de autorización."
            )

        if self.conversation_id is not None:
            conversation = self.conversation

            if self.authorization_relationship_id is not None:
                if (
                    conversation.conversation_type
                    != ConversationType.CHILD_CHILD
                    or conversation.pair_id is None
                    or self.authorization_relationship.pair_id
                    != conversation.pair_id
                ):
                    errors["authorization_relationship"] = (
                        "La ContactRelationship debe pertenecer "
                        "al ContactPair CHILD_CHILD de la Conversation."
                    )

            if self.guardian_relationship_id is not None:
                relationship = self.guardian_relationship
                if (
                    conversation.conversation_type
                    != ConversationType.CHILD_ADULT
                    or relationship.child_id != conversation.child_id
                    or relationship.guardian_id != conversation.adult_id
                ):
                    errors["guardian_relationship"] = (
                        "La GuardianRelationship no coincide con la "
                        "pareja CHILD_ADULT de la Conversation."
                    )

            if self.adult_contact_relationship_id is not None:
                relationship = self.adult_contact_relationship
                if (
                    conversation.conversation_type
                    != ConversationType.CHILD_ADULT
                    or relationship.child_id != conversation.child_id
                    or relationship.adult_id != conversation.adult_id
                ):
                    errors["adult_contact_relationship"] = (
                        "La AdultContactRelationship no coincide con la "
                        "pareja CHILD_ADULT de la Conversation."
                    )

            if self.sender_id is not None:
                if conversation.conversation_type == ConversationType.CHILD_CHILD:
                    pair = conversation.pair
                    valid_senders = (pair.child_a_id, pair.child_b_id)
                else:
                    valid_senders = (conversation.child_id, conversation.adult_id)

                if self.sender_id not in valid_senders:
                    errors["sender"] = (
                        "El sender debe participar en la Conversation."
                    )

        if errors:
            raise ValidationError(errors)

    def __str__(self):
        return (
            f"Message {self.pk} "
            f"(conversation={self.conversation_id}, "
            f"sequence={self.sequence})"
        )
