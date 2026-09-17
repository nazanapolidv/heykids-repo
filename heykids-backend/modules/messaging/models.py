import uuid

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q

from modules.contacts.models import (
    ContactPair,
    ContactRelationship,
)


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

    pair = models.OneToOneField(
        ContactPair,
        on_delete=models.PROTECT,
        related_name="conversation",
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
        ]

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

    authorization_relationship = models.ForeignKey(
        ContactRelationship,
        on_delete=models.PROTECT,
        related_name="messaging_messages",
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

        if (
            self.conversation_id is not None
            and self.authorization_relationship_id is not None
            and self.authorization_relationship.pair_id
            != self.conversation.pair_id
        ):
            errors["authorization_relationship"] = (
                "La ContactRelationship debe pertenecer "
                "al ContactPair de la Conversation."
            )

        if (
            self.conversation_id is not None
            and self.sender_id is not None
        ):
            pair = self.conversation.pair

            if self.sender_id not in (
                pair.child_a_id,
                pair.child_b_id,
            ):
                errors["sender"] = (
                    "El sender debe participar "
                    "en la Conversation."
                )

        if errors:
            raise ValidationError(errors)

    def __str__(self):
        return (
            f"Message {self.pk} "
            f"(conversation={self.conversation_id}, "
            f"sequence={self.sequence})"
        )
