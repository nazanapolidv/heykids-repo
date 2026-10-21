"""M7 persistence baseline: no dispatch, authorization grants or plaintext.

These rows are *not* a security capability. In particular, an AlertRecipient
never grants read access by itself: the future read service must revalidate
current guardianship, membership, account status and preventive exclusions.
Cross-table coherence in clean() is defense in depth; it does NOT run for
bulk_create()/QuerySet.update() and cannot substitute transactional services.
"""

import uuid

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.utils import timezone
from django.db.models import Q

from modules.accounts.models import UserType


AUDIENCE_CAPTURE_VERSION = "audience-capture-v1"


class Alert(models.Model):
    """At most one alert per (ModerationDecision, subject CHILD)."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    trigger_decision = models.ForeignKey(
        "moderation.ModerationDecision",
        on_delete=models.PROTECT,
        related_name="alerts",
    )
    subject_child = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="alerts_as_subject",
    )
    # Event time remains authoritative on trigger_decision.created_at.
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        constraints = [
            models.UniqueConstraint(
                fields=["trigger_decision", "subject_child"],
                name="alerts_decision_subject_uniq",
            ),
        ]
        indexes = [
            models.Index(fields=["subject_child", "created_at"], name="alerts_subject_created_idx"),
        ]

    def clean(self):
        super().clean()
        if self.subject_child_id and self.subject_child.user_type != UserType.CHILD:
            raise ValidationError({"subject_child": "Debe ser un usuario CHILD."})


class AlertEvidence(models.Model):
    """An evidence row points to *exactly one* M5 or M6 source."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    alert = models.ForeignKey(
        "alerts.Alert", on_delete=models.PROTECT, related_name="evidence_links"
    )
    moderation_signal = models.ForeignKey(
        "moderation.ModerationSignal",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="alert_evidence_links",
    )
    risk_assessment = models.ForeignKey(
        "risk.RiskAssessment",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="alert_evidence_links",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at", "id"]
        constraints = [
            models.CheckConstraint(
                condition=(
                    Q(moderation_signal__isnull=False, risk_assessment__isnull=True)
                    | Q(moderation_signal__isnull=True, risk_assessment__isnull=False)
                ),
                name="alerts_evidence_one_source",
            ),
            models.UniqueConstraint(
                fields=["alert", "moderation_signal"],
                condition=Q(moderation_signal__isnull=False),
                name="alerts_evidence_m5_unique",
            ),
            models.UniqueConstraint(
                fields=["alert", "risk_assessment"],
                condition=Q(risk_assessment__isnull=False),
                name="alerts_evidence_m6_unique",
            ),
        ]

    def clean(self):
        super().clean()
        if not self.alert_id:
            return
        if self.moderation_signal_id and self.risk_assessment_id:
            raise ValidationError("Una sola fuente de evidencia por fila.")
        if self.moderation_signal_id:
            if self.moderation_signal.decision_id != self.alert.trigger_decision_id:
                raise ValidationError("La señal M5 pertenece a otra decisión.")
        if self.risk_assessment_id:
            assessment = self.risk_assessment
            if (assessment.trigger_decision_id != self.alert.trigger_decision_id
                    or assessment.subject_child_id != self.alert.subject_child_id):
                raise ValidationError("La evaluación M6 no corresponde a la alerta.")


class AlertAudienceCapture(models.Model):
    """Proof of a completed snapshot, *including* a valid empty snapshot.

    The capture row and ALL candidate rows must be committed together in a
    single DB transaction. Absence means historical eligibility is unproven.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    moderation_decision = models.ForeignKey(
        "moderation.ModerationDecision",
        on_delete=models.PROTECT,
        related_name="alert_audience_captures",
    )
    subject_child = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="alert_audience_captures_as_subject",
    )
    family = models.ForeignKey(
        "families.Family",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="alert_audience_captures",
    )
    capture_version = models.CharField(max_length=64, default=AUDIENCE_CAPTURE_VERSION)
    # NULL hasta completar atómicamente los candidatos históricos.
    completed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["completed_at", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["moderation_decision", "subject_child"],
                name="alerts_capture_dec_child_uniq",
            ),
        ]

    def clean(self):
        super().clean()
        if self.subject_child_id and self.subject_child.user_type != UserType.CHILD:
            raise ValidationError({"subject_child": "Debe ser un usuario CHILD."})


class AlertAudienceAtEvent(models.Model):
    """Historical candidate, never a permission to read an alert."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    capture = models.ForeignKey(
        "alerts.AlertAudienceCapture",
        on_delete=models.PROTECT,
        related_name="candidates",
    )
    guardian = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="alert_audience_candidates",
    )
    guardian_relationship = models.ForeignKey(
        "families.GuardianRelationship",
        on_delete=models.PROTECT,
        related_name="alert_audience_candidates",
    )
    captured_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["captured_at", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["capture", "guardian"],
                name="alerts_candidate_guardian_uniq",
            ),
            models.UniqueConstraint(
                fields=["capture", "guardian_relationship"],
                name="alerts_candidate_relation_uniq",
            ),
        ]

    def clean(self):
        super().clean()
        if not (self.capture_id and self.guardian_id and self.guardian_relationship_id):
            return
        relationship = self.guardian_relationship
        capture = self.capture
        if (relationship.guardian_id != self.guardian_id
                or relationship.child_id != capture.subject_child_id
                or relationship.family_id != capture.family_id):
            raise ValidationError("La tutela no coincide con la audiencia histórica.")
        if self.guardian.user_type != UserType.ADULT:
            raise ValidationError({"guardian": "Debe ser un usuario ADULT."})


class AlertRecipient(models.Model):
    """One explicitly selected recipient per alert; NEVER an authorization oracle.

    audience_candidate is the exact historical candidate on which the grant
    was based. The actual guardian relationship is reachable from that row.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    alert = models.ForeignKey(
        "alerts.Alert", on_delete=models.PROTECT, related_name="recipient_grants"
    )
    recipient = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="alert_recipient_grants",
    )
    audience_candidate = models.ForeignKey(
        "alerts.AlertAudienceAtEvent",
        on_delete=models.PROTECT,
        related_name="recipient_grants",
    )
    granted_at = models.DateTimeField(auto_now_add=True)
    read_at = models.DateTimeField(null=True, blank=True)
    access_revoked_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["granted_at", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["alert", "recipient"],
                name="alerts_recipient_alert_adult_uniq",
            ),
        ]
        indexes = [
            models.Index(fields=["recipient", "read_at"], name="alerts_recipient_read_idx"),
        ]

    def clean(self):
        super().clean()
        if not (self.alert_id and self.recipient_id and self.audience_candidate_id):
            return
        candidate = self.audience_candidate
        capture = candidate.capture
        alert = self.alert
        if self.recipient.user_type != UserType.ADULT:
            raise ValidationError({"recipient": "Debe ser un usuario ADULT."})
        if (candidate.guardian_id != self.recipient_id
                or capture.moderation_decision_id != alert.trigger_decision_id
                or capture.subject_child_id != alert.subject_child_id):
            raise ValidationError("El destinatario no coincide con el candidato original.")



class AlertDeliveryChannel(models.TextChoices):
    WS_REFRESH = "WS_REFRESH", "WebSocket refresh"


class AlertDeliveryStatus(models.TextChoices):
    PENDING = "PENDING", "Pendiente"
    PROCESSING = "PROCESSING", "En procesamiento"
    RETRY = "RETRY", "Reintento pendiente"
    TRANSPORT_ACCEPTED = "TRANSPORT_ACCEPTED", "Aceptado por transporte"
    EXHAUSTED = "EXHAUSTED", "Reintentos agotados"
    CANCELLED = "CANCELLED", "Cancelado"


class AlertDeliveryErrorCode(models.TextChoices):
    TRANSPORT_UNAVAILABLE = "TRANSPORT_UNAVAILABLE", "Transporte no disponible"
    TRANSPORT_FAILED = "TRANSPORT_FAILED", "Fallo del transporte"
    AUTHORIZATION_LOST = "AUTHORIZATION_LOST", "Autorización perdida"
    ATTEMPT_LIMIT = "ATTEMPT_LIMIT", "Límite de intentos"


class AlertDelivery(models.Model):
    """Outbox durable por concesión y canal.

    No almacena contenido del mensaje ni payload sensible.
    TRANSPORT_ACCEPTED no acredita recepción por el dispositivo.
    """

    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False,
    )

    recipient_grant = models.ForeignKey(
        "alerts.AlertRecipient",
        on_delete=models.PROTECT,
        related_name="deliveries",
    )

    channel = models.CharField(
        max_length=24,
        choices=AlertDeliveryChannel.choices,
        default=AlertDeliveryChannel.WS_REFRESH,
    )

    status = models.CharField(
        max_length=24,
        choices=AlertDeliveryStatus.choices,
        default=AlertDeliveryStatus.PENDING,
    )

    attempt_count = models.PositiveIntegerField(default=0)

    next_attempt_at = models.DateTimeField(
        default=timezone.now,
        null=True,
        blank=True,
    )

    lease_token = models.UUIDField(
        null=True,
        blank=True,
    )

    lease_until = models.DateTimeField(
        null=True,
        blank=True,
    )

    transport_accepted_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    last_error_code = models.CharField(
        max_length=40,
        choices=AlertDeliveryErrorCode.choices,
        blank=True,
        default="",
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["created_at", "id"]

        constraints = [
            models.UniqueConstraint(
                fields=["recipient_grant", "channel"],
                name="alerts_delivery_grant_channel_uniq",
            ),
            models.CheckConstraint(
                condition=Q(
                    status__in=AlertDeliveryStatus.values
                ),
                name="alerts_delivery_status_valid",
            ),
            models.CheckConstraint(
                condition=Q(
                    channel__in=AlertDeliveryChannel.values
                ),
                name="alerts_delivery_channel_valid",
            ),
            models.CheckConstraint(
                condition=Q(
                    last_error_code__in=(
                        [""] + AlertDeliveryErrorCode.values
                    )
                ),
                name="alerts_delivery_error_valid",
            ),
            models.CheckConstraint(
                condition=(
                    Q(
                        status=AlertDeliveryStatus.PROCESSING,
                        lease_token__isnull=False,
                        lease_until__isnull=False,
                    )
                    |
                    (
                        ~Q(status=AlertDeliveryStatus.PROCESSING)
                        & Q(
                            lease_token__isnull=True,
                            lease_until__isnull=True,
                        )
                    )
                ),
                name="alerts_delivery_lease_valid",
            ),
            models.CheckConstraint(
                condition=(
                    Q(
                        status=AlertDeliveryStatus.TRANSPORT_ACCEPTED,
                        transport_accepted_at__isnull=False,
                    )
                    |
                    (
                        ~Q(
                            status=AlertDeliveryStatus.TRANSPORT_ACCEPTED
                        )
                        & Q(transport_accepted_at__isnull=True)
                    )
                ),
                name="alerts_delivery_accept_valid",
            ),
            models.CheckConstraint(
                condition=(
                    ~Q(
                        status__in=[
                            AlertDeliveryStatus.PENDING,
                            AlertDeliveryStatus.RETRY,
                        ]
                    )
                    | Q(next_attempt_at__isnull=False)
                ),
                name="alerts_delivery_due_valid",
            ),
        ]

        indexes = [
            models.Index(
                fields=["status", "next_attempt_at"],
                name="alerts_delivery_due_idx",
            ),
            models.Index(
                fields=["status", "lease_until"],
                name="alerts_delivery_lease_idx",
            ),
        ]
