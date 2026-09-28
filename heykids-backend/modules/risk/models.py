import uuid

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import F, Q

from modules.accounts.models import UserType
from modules.messaging.models import ConversationType
from modules.moderation.enums import (
    ModerationCategory,
    PolicyScope,
    ProtectionLevel,
)
from modules.risk.enums import (
    RiskCorrelationFamily,
    RiskOutcome,
    RiskPerspectiveRole,
)


def _validate_conversation_participants(
    *,
    conversation,
    subject_child_id,
    counterparty_id,
):
    errors = {}

    if subject_child_id is None or counterparty_id is None:
        return errors

    if conversation.conversation_type == ConversationType.CHILD_ADULT:
        if subject_child_id != conversation.child_id:
            errors["subject_child"] = (
                "subject_child debe coincidir con el CHILD "
                "de la Conversation."
            )

        if counterparty_id != conversation.adult_id:
            errors["counterparty"] = (
                "counterparty debe coincidir con el ADULT "
                "de la Conversation."
            )

        return errors

    if conversation.conversation_type == ConversationType.CHILD_CHILD:
        pair = conversation.pair

        participant_ids = {
            pair.child_a_id,
            pair.child_b_id,
        }

        if subject_child_id not in participant_ids:
            errors["subject_child"] = (
                "subject_child debe pertenecer al ContactPair "
                "de la Conversation."
            )

        if counterparty_id not in participant_ids:
            errors["counterparty"] = (
                "counterparty debe pertenecer al ContactPair "
                "de la Conversation."
            )

        if (
            subject_child_id in participant_ids
            and counterparty_id in participant_ids
            and subject_child_id == counterparty_id
        ):
            errors["counterparty"] = (
                "counterparty debe ser el otro CHILD "
                "del ContactPair."
            )

    return errors


class RiskEvidence(models.Model):
    """
    Perspectiva normalizada y durable derivada de una ModerationSignal.

    No contiene plaintext ni material extraído del contenido del mensaje.
    """

    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False,
    )

    source_signal = models.ForeignKey(
        "moderation.ModerationSignal",
        on_delete=models.PROTECT,
        related_name="risk_evidence",
    )

    subject_child = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="risk_evidence_as_subject",
    )

    counterparty = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="risk_evidence_as_counterparty",
    )

    perspective_role = models.CharField(
        max_length=20,
        choices=RiskPerspectiveRole.choices,
    )

    correlation_family = models.CharField(
        max_length=32,
        choices=RiskCorrelationFamily.choices,
    )

    policy_scope = models.CharField(
        max_length=32,
        choices=PolicyScope.choices,
    )

    category = models.CharField(
        max_length=32,
        choices=ModerationCategory.choices,
    )

    rule_code = models.CharField(
        max_length=96,
    )

    protection_level = models.CharField(
        max_length=20,
        choices=ProtectionLevel.choices,
    )

    normalization_version = models.CharField(
        max_length=64,
    )

    occurred_at = models.DateTimeField()

    created_at = models.DateTimeField(
        auto_now_add=True,
    )

    class Meta:
        ordering = ["occurred_at", "id"]

        constraints = [
            models.UniqueConstraint(
                fields=[
                    "source_signal",
                    "subject_child",
                    "perspective_role",
                    "normalization_version",
                ],
                name="risk_ev_source_subject_role_norm_uniq",
            ),
            models.CheckConstraint(
                condition=Q(
                    perspective_role__in=RiskPerspectiveRole.values,
                ),
                name="risk_ev_role_valid",
            ),
            models.CheckConstraint(
                condition=Q(
                    correlation_family__in=RiskCorrelationFamily.values,
                ),
                name="risk_ev_family_valid",
            ),
            models.CheckConstraint(
                condition=Q(
                    policy_scope__in=PolicyScope.values,
                ),
                name="risk_ev_scope_valid",
            ),
            models.CheckConstraint(
                condition=Q(
                    category__in=ModerationCategory.values,
                ),
                name="risk_ev_category_valid",
            ),
            models.CheckConstraint(
                condition=Q(
                    protection_level__in=[
                        ProtectionLevel.ORDINARY_SIGNAL,
                        ProtectionLevel.PRIORITY_SIGNAL,
                    ],
                ),
                name="risk_ev_protection_valid",
            ),
            models.CheckConstraint(
                condition=~Q(rule_code=""),
                name="risk_ev_rule_nonempty",
            ),
            models.CheckConstraint(
                condition=~Q(normalization_version=""),
                name="risk_ev_norm_nonempty",
            ),
            models.CheckConstraint(
                condition=~Q(
                    subject_child=F("counterparty"),
                ),
                name="risk_ev_subject_counter_diff",
            ),
        ]

        indexes = [
            models.Index(
                fields=[
                    "subject_child",
                    "occurred_at",
                ],
                name="risk_ev_subject_time_idx",
            ),
            models.Index(
                fields=[
                    "subject_child",
                    "perspective_role",
                    "occurred_at",
                ],
                name="risk_ev_subject_role_time_idx",
            ),
            models.Index(
                fields=[
                    "subject_child",
                    "category",
                    "occurred_at",
                ],
                name="risk_ev_subject_cat_time_idx",
            ),
            models.Index(
                fields=[
                    "subject_child",
                    "counterparty",
                    "occurred_at",
                ],
                name="risk_ev_subject_cp_time_idx",
            ),
        ]

    def clean(self):
        super().clean()

        errors = {}

        if (
            self.subject_child_id is not None
            and self.subject_child.user_type != UserType.CHILD
        ):
            errors["subject_child"] = (
                "subject_child debe corresponder a una cuenta CHILD."
            )

        if (
            self.subject_child_id is not None
            and self.counterparty_id is not None
            and self.subject_child_id == self.counterparty_id
        ):
            errors["counterparty"] = (
                "counterparty debe ser distinto de subject_child."
            )

        if (
            not isinstance(self.rule_code, str)
            or not self.rule_code.strip()
        ):
            errors["rule_code"] = (
                "rule_code no puede estar vacío."
            )

        if (
            not isinstance(self.normalization_version, str)
            or not self.normalization_version.strip()
        ):
            errors["normalization_version"] = (
                "normalization_version no puede estar vacío."
            )

        if self.source_signal_id is not None:
            signal = self.source_signal
            decision = signal.decision

            if self.policy_scope != decision.policy_scope:
                errors["policy_scope"] = (
                    "policy_scope debe coincidir con "
                    "ModerationDecision.policy_scope."
                )

            if self.category != signal.category:
                errors["category"] = (
                    "category debe coincidir con "
                    "ModerationSignal.category."
                )

            if self.rule_code != signal.rule_code:
                errors["rule_code"] = (
                    "rule_code debe coincidir con "
                    "ModerationSignal.rule_code."
                )

            if self.protection_level != signal.protection_level:
                errors["protection_level"] = (
                    "protection_level debe coincidir con "
                    "ModerationSignal.protection_level."
                )

            if self.occurred_at != decision.created_at:
                errors["occurred_at"] = (
                    "occurred_at debe coincidir con "
                    "ModerationDecision.created_at."
                )

            participant_errors = _validate_conversation_participants(
                conversation=decision.conversation,
                subject_child_id=self.subject_child_id,
                counterparty_id=self.counterparty_id,
            )

            for field, message in participant_errors.items():
                errors.setdefault(field, message)

        if errors:
            raise ValidationError(errors)

    def __str__(self):
        return (
            f"{self.correlation_family}:"
            f"{self.perspective_role} "
            f"({self.subject_child_id})"
        )


class RiskAssessment(models.Model):
    """
    Resultado durable de aplicar una policy Risk a un grupo normalizado.
    """

    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False,
    )

    trigger_decision = models.ForeignKey(
        "moderation.ModerationDecision",
        on_delete=models.PROTECT,
        related_name="risk_assessments",
    )

    subject_child = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="risk_assessments_as_subject",
    )

    counterparty = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="risk_assessments_as_counterparty",
    )

    perspective_role = models.CharField(
        max_length=20,
        choices=RiskPerspectiveRole.choices,
    )

    correlation_family = models.CharField(
        max_length=32,
        choices=RiskCorrelationFamily.choices,
    )

    normalization_version = models.CharField(
        max_length=64,
    )

    policy_version = models.CharField(
        max_length=64,
    )

    outcome = models.CharField(
        max_length=20,
        choices=RiskOutcome.choices,
    )

    assessment_rule_code = models.CharField(
        max_length=96,
    )

    window_start = models.DateTimeField()

    window_end = models.DateTimeField()

    created_at = models.DateTimeField(
        auto_now_add=True,
    )

    class Meta:
        ordering = ["created_at", "id"]

        constraints = [
            models.UniqueConstraint(
                fields=[
                    "trigger_decision",
                    "subject_child",
                    "counterparty",
                    "perspective_role",
                    "correlation_family",
                    "normalization_version",
                    "policy_version",
                ],
                name="risk_assess_trigger_group_ver_uniq",
            ),
            models.CheckConstraint(
                condition=Q(
                    perspective_role__in=RiskPerspectiveRole.values,
                ),
                name="risk_assess_role_valid",
            ),
            models.CheckConstraint(
                condition=Q(
                    correlation_family__in=RiskCorrelationFamily.values,
                ),
                name="risk_assess_family_valid",
            ),
            models.CheckConstraint(
                condition=Q(
                    outcome__in=RiskOutcome.values,
                ),
                name="risk_assess_outcome_valid",
            ),
            models.CheckConstraint(
                condition=~Q(normalization_version=""),
                name="risk_assess_norm_nonempty",
            ),
            models.CheckConstraint(
                condition=~Q(policy_version=""),
                name="risk_assess_policy_nonempty",
            ),
            models.CheckConstraint(
                condition=~Q(assessment_rule_code=""),
                name="risk_assess_rule_nonempty",
            ),
            models.CheckConstraint(
                condition=Q(
                    window_start__lte=F("window_end"),
                ),
                name="risk_assess_window_valid",
            ),
            models.CheckConstraint(
                condition=~Q(
                    subject_child=F("counterparty"),
                ),
                name="risk_assess_subject_counter_diff",
            ),
        ]

        indexes = [
            models.Index(
                fields=[
                    "subject_child",
                    "created_at",
                ],
                name="risk_as_subject_created_idx",
            ),
            models.Index(
                fields=[
                    "subject_child",
                    "outcome",
                    "created_at",
                ],
                name="risk_as_subj_out_created_idx",
            ),
            models.Index(
                fields=[
                    "subject_child",
                    "correlation_family",
                    "created_at",
                ],
                name="risk_assess_subject_family_idx",
            ),
            models.Index(
                fields=[
                    "subject_child",
                    "counterparty",
                    "created_at",
                ],
                name="risk_assess_subject_cp_idx",
            ),
            models.Index(
                fields=[
                    "normalization_version",
                    "policy_version",
                    "created_at",
                ],
                name="risk_assess_versions_idx",
            ),
        ]

    def clean(self):
        super().clean()

        errors = {}

        if (
            self.subject_child_id is not None
            and self.subject_child.user_type != UserType.CHILD
        ):
            errors["subject_child"] = (
                "subject_child debe corresponder a una cuenta CHILD."
            )

        if (
            self.subject_child_id is not None
            and self.counterparty_id is not None
            and self.subject_child_id == self.counterparty_id
        ):
            errors["counterparty"] = (
                "counterparty debe ser distinto de subject_child."
            )

        if (
            not isinstance(self.normalization_version, str)
            or not self.normalization_version.strip()
        ):
            errors["normalization_version"] = (
                "normalization_version no puede estar vacío."
            )

        if (
            not isinstance(self.policy_version, str)
            or not self.policy_version.strip()
        ):
            errors["policy_version"] = (
                "policy_version no puede estar vacío."
            )

        if (
            not isinstance(self.assessment_rule_code, str)
            or not self.assessment_rule_code.strip()
        ):
            errors["assessment_rule_code"] = (
                "assessment_rule_code no puede estar vacío."
            )

        if (
            self.window_start is not None
            and self.window_end is not None
            and self.window_start > self.window_end
        ):
            errors["window_end"] = (
                "window_end no puede ser anterior a window_start."
            )

        if self.trigger_decision_id is not None:
            participant_errors = _validate_conversation_participants(
                conversation=self.trigger_decision.conversation,
                subject_child_id=self.subject_child_id,
                counterparty_id=self.counterparty_id,
            )

            for field, message in participant_errors.items():
                errors.setdefault(field, message)

        if errors:
            raise ValidationError(errors)

    def __str__(self):
        return (
            f"{self.outcome}:{self.assessment_rule_code} "
            f"({self.subject_child_id})"
        )


class RiskAssessmentEvidence(models.Model):
    """
    Relación durable entre una evaluación y la evidencia exacta utilizada.
    """

    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False,
    )

    assessment = models.ForeignKey(
        RiskAssessment,
        on_delete=models.PROTECT,
        related_name="evidence_links",
    )

    evidence = models.ForeignKey(
        RiskEvidence,
        on_delete=models.PROTECT,
        related_name="assessment_links",
    )

    created_at = models.DateTimeField(
        auto_now_add=True,
    )

    class Meta:
        ordering = ["created_at", "id"]

        constraints = [
            models.UniqueConstraint(
                fields=[
                    "assessment",
                    "evidence",
                ],
                name="risk_assess_evidence_unique",
            ),
        ]

    def clean(self):
        super().clean()

        if (
            self.assessment_id is None
            or self.evidence_id is None
        ):
            return

        assessment = self.assessment
        evidence = self.evidence
        errors = {}

        if evidence.subject_child_id != assessment.subject_child_id:
            errors["evidence"] = (
                "La evidencia debe pertenecer al mismo subject_child "
                "del RiskAssessment."
            )

        if evidence.counterparty_id != assessment.counterparty_id:
            errors["evidence"] = (
                "La evidencia debe pertenecer a la misma counterparty "
                "del RiskAssessment."
            )

        if evidence.perspective_role != assessment.perspective_role:
            errors["evidence"] = (
                "La evidencia debe tener la misma perspective_role "
                "del RiskAssessment."
            )

        if (
            evidence.correlation_family
            != assessment.correlation_family
        ):
            errors["evidence"] = (
                "La evidencia debe tener la misma correlation_family "
                "del RiskAssessment."
            )

        if (
            evidence.normalization_version
            != assessment.normalization_version
        ):
            errors["evidence"] = (
                "La evidencia debe tener la misma "
                "normalization_version del RiskAssessment."
            )

        if not (
            assessment.window_start
            <= evidence.occurred_at
            <= assessment.window_end
        ):
            errors["evidence"] = (
                "La evidencia debe encontrarse dentro de la ventana "
                "temporal del RiskAssessment."
            )

        if errors:
            raise ValidationError(errors)

    def __str__(self):
        return (
            f"{self.assessment_id}:{self.evidence_id}"
        )
