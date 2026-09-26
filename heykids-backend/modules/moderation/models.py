import uuid

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q

from modules.moderation.enums import (
    DeliveryDecision,
    ModerationCategory,
    PolicyScope,
    ProtectionLevel,
)


FINGERPRINT_DIGEST_BYTES = 32


class ModerationDecision(models.Model):
    """
    Resultado durable de Moderation para una operación de SEND.

    No persiste plaintext ni fragmentos detectados.

    Para mensajes admitidos, `message` referencia el Message durable.
    Para BLOCK, `message` permanece NULL y la decisión conserva la
    identidad idempotente del intento.
    """

    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False,
    )

    conversation = models.ForeignKey(
        "messaging.Conversation",
        on_delete=models.PROTECT,
        related_name="moderation_decisions",
    )

    sender = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="moderation_decisions_as_sender",
    )

    client_message_id = models.UUIDField()

    policy_scope = models.CharField(
        max_length=32,
        choices=PolicyScope.choices,
    )

    delivery_decision = models.CharField(
        max_length=20,
        choices=DeliveryDecision.choices,
    )

    protection_level = models.CharField(
        max_length=20,
        choices=ProtectionLevel.choices,
    )

    policy_version = models.CharField(
        max_length=64,
    )

    body_fingerprint = models.BinaryField(
        editable=False,
    )

    fingerprint_key_version = models.CharField(
        max_length=64,
    )

    message = models.OneToOneField(
        "messaging.Message",
        on_delete=models.PROTECT,
        related_name="moderation_decision",
        null=True,
        blank=True,
    )

    created_at = models.DateTimeField(
        auto_now_add=True,
    )

    class Meta:
        ordering = ["-created_at"]

        constraints = [
            models.UniqueConstraint(
                fields=[
                    "sender",
                    "client_message_id",
                ],
                name="moderation_dec_sender_client_unique",
            ),
            models.CheckConstraint(
                condition=Q(
                    policy_scope__in=PolicyScope.values,
                ),
                name="moderation_dec_policy_scope_valid",
            ),
            models.CheckConstraint(
                condition=Q(
                    delivery_decision__in=DeliveryDecision.values,
                ),
                name="moderation_dec_delivery_valid",
            ),
            models.CheckConstraint(
                condition=Q(
                    protection_level__in=ProtectionLevel.values,
                ),
                name="moderation_dec_protection_valid",
            ),
            models.CheckConstraint(
                condition=(
                    Q(
                        delivery_decision=DeliveryDecision.BLOCK,
                        message__isnull=True,
                    )
                    | Q(
                        delivery_decision__in=[
                            DeliveryDecision.ALLOW,
                            DeliveryDecision.ALLOW_WITH_FLAG,
                        ],
                        message__isnull=False,
                    )
                ),
                name="moderation_dec_message_consistent",
            ),
            models.CheckConstraint(
                condition=(
                    Q(
                        delivery_decision=DeliveryDecision.ALLOW,
                        protection_level=ProtectionLevel.NONE,
                    )
                    | (
                        Q(
                            delivery_decision__in=[
                                DeliveryDecision.ALLOW_WITH_FLAG,
                                DeliveryDecision.BLOCK,
                            ]
                        )
                        & ~Q(
                            protection_level=ProtectionLevel.NONE,
                        )
                    )
                ),
                name="moderation_dec_protection_consistent",
            ),
            models.CheckConstraint(
                condition=~Q(policy_version=""),
                name="moderation_dec_policy_version_nonempty",
            ),
            models.CheckConstraint(
                condition=~Q(fingerprint_key_version=""),
                name="moderation_dec_key_version_nonempty",
            ),
        ]

        indexes = [
            models.Index(
                fields=[
                    "conversation",
                    "created_at",
                ],
                name="mod_dec_conv_created_idx",
            ),
            models.Index(
                fields=[
                    "protection_level",
                    "created_at",
                ],
                name="mod_dec_prot_created_idx",
            ),
        ]

    def clean(self):
        super().clean()

        errors = {}

        fingerprint = self.body_fingerprint

        if (
            not isinstance(
                fingerprint,
                (bytes, bytearray, memoryview),
            )
            or len(fingerprint) != FINGERPRINT_DIGEST_BYTES
        ):
            errors["body_fingerprint"] = (
                "body_fingerprint debe contener "
                "exactamente 32 bytes."
            )

        if (
            not isinstance(self.policy_version, str)
            or not self.policy_version.strip()
        ):
            errors["policy_version"] = (
                "policy_version no puede estar vacío."
            )

        if (
            not isinstance(
                self.fingerprint_key_version,
                str,
            )
            or not self.fingerprint_key_version.strip()
        ):
            errors["fingerprint_key_version"] = (
                "fingerprint_key_version no puede estar vacío."
            )

        if self.message_id is not None:
            message = self.message

            if (
                self.conversation_id is not None
                and message.conversation_id
                != self.conversation_id
            ):
                errors["message"] = (
                    "El Message debe pertenecer a la misma "
                    "Conversation que ModerationDecision."
                )

            if (
                self.sender_id is not None
                and message.sender_id != self.sender_id
            ):
                errors["sender"] = (
                    "El sender de ModerationDecision debe coincidir "
                    "con el sender del Message."
                )

            if (
                self.client_message_id is not None
                and message.client_message_id
                != self.client_message_id
            ):
                errors["client_message_id"] = (
                    "client_message_id debe coincidir con el "
                    "Message asociado."
                )

        if errors:
            raise ValidationError(errors)

    def __str__(self):
        return (
            f"{self.delivery_decision} "
            f"{self.sender_id}:{self.client_message_id}"
        )


class ModerationSignal(models.Model):
    """
    Detección estructurada producida por una regla de Moderation.

    No contiene plaintext ni fragmentos sensibles.
    """

    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False,
    )

    decision = models.ForeignKey(
        ModerationDecision,
        on_delete=models.PROTECT,
        related_name="signals",
    )

    category = models.CharField(
        max_length=32,
        choices=ModerationCategory.choices,
    )

    rule_code = models.CharField(
        max_length=96,
    )

    delivery_effect = models.CharField(
        max_length=20,
        choices=DeliveryDecision.choices,
    )

    protection_level = models.CharField(
        max_length=20,
        choices=ProtectionLevel.choices,
    )

    created_at = models.DateTimeField(
        auto_now_add=True,
    )

    class Meta:
        ordering = ["created_at", "id"]

        constraints = [
            models.UniqueConstraint(
                fields=[
                    "decision",
                    "rule_code",
                ],
                name="moderation_signal_dec_rule_unique",
            ),
            models.CheckConstraint(
                condition=Q(
                    category__in=ModerationCategory.values,
                ),
                name="moderation_signal_category_valid",
            ),
            models.CheckConstraint(
                condition=Q(
                    delivery_effect__in=[
                        DeliveryDecision.ALLOW_WITH_FLAG,
                        DeliveryDecision.BLOCK,
                    ],
                ),
                name="moderation_signal_effect_valid",
            ),
            models.CheckConstraint(
                condition=Q(
                    protection_level__in=[
                        ProtectionLevel.ORDINARY_SIGNAL,
                        ProtectionLevel.PRIORITY_SIGNAL,
                    ],
                ),
                name="moderation_signal_protection_valid",
            ),
            models.CheckConstraint(
                condition=~Q(rule_code=""),
                name="moderation_signal_rule_nonempty",
            ),
        ]

        indexes = [
            models.Index(
                fields=[
                    "category",
                    "created_at",
                ],
                name="mod_sig_cat_created_idx",
            ),
            models.Index(
                fields=[
                    "protection_level",
                    "created_at",
                ],
                name="mod_sig_prot_created_idx",
            ),
        ]

    def clean(self):
        super().clean()

        if (
            not isinstance(self.rule_code, str)
            or not self.rule_code.strip()
        ):
            raise ValidationError(
                {
                    "rule_code": (
                        "rule_code no puede estar vacío."
                    )
                }
            )

    def __str__(self):
        return (
            f"{self.category}:{self.rule_code} "
            f"({self.decision_id})"
        )
