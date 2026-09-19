import uuid

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import F, Q

from modules.accounts.models import UserType


class ContactPair(models.Model):
    """
    Par canónico de identidades CHILD que pueden participar
    en un workflow de contacto.

    Es una entidad técnica interna. No representa por sí misma
    autorización para comunicarse.

    El orden de los CHILD es canónico:
    child_a UUID < child_b UUID.
    """

    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False,
    )

    child_a = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="contact_pairs_as_child_a",
    )

    child_b = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="contact_pairs_as_child_b",
    )

    created_at = models.DateTimeField(
        auto_now_add=True,
    )

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=~Q(child_a=F("child_b")),
                name="contacts_pair_distinct_children",
            ),
            models.CheckConstraint(
                condition=Q(child_a__lt=F("child_b")),
                name="contacts_pair_canonical_order",
            ),
            models.UniqueConstraint(
                fields=["child_a", "child_b"],
                name="contacts_pair_children_unique",
            ),
        ]

    def clean(self):
        super().clean()

        errors = {}

        if (
            self.child_a_id is not None
            and self.child_a.user_type != UserType.CHILD
        ):
            errors["child_a"] = (
                "ContactPair solo puede contener cuentas infantiles."
            )

        if (
            self.child_b_id is not None
            and self.child_b.user_type != UserType.CHILD
        ):
            errors["child_b"] = (
                "ContactPair solo puede contener cuentas infantiles."
            )

        if errors:
            raise ValidationError(errors)

    def __str__(self):
        return f"{self.child_a} ↔ {self.child_b}"


class DiscoveryMethod(models.TextChoices):
    ALIAS = "ALIAS", "Alias"
    QR = "QR", "QR"


class DiscoveryTokenStatus(models.TextChoices):
    ISSUED = "ISSUED", "Emitido"
    USED = "USED", "Utilizado"
    REVOKED = "REVOKED", "Revocado"


class ContactRequestStatus(models.TextChoices):
    PENDING = "PENDING", "Pendiente"
    APPROVED = "APPROVED", "Aprobada"
    REJECTED = "REJECTED", "Rechazada"
    CANCELLED = "CANCELLED", "Cancelada"


class ContactApprovalDecision(models.TextChoices):
    PENDING = "PENDING", "Pendiente"
    APPROVED = "APPROVED", "Aprobada"
    REJECTED = "REJECTED", "Rechazada"


class ContactDiscoveryToken(models.Model):
    """
    Token efímero utilizado para descubrir una identidad CHILD mediante QR.

    El token original nunca se persiste. Solo se almacena su hash.
    """

    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False,
    )

    child = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="contact_discovery_tokens",
    )

    token_hash = models.CharField(
        max_length=64,
        unique=True,
        editable=False,
    )

    status = models.CharField(
        max_length=10,
        choices=DiscoveryTokenStatus.choices,
        default=DiscoveryTokenStatus.ISSUED,
    )

    expires_at = models.DateTimeField()

    used_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="used_contact_discovery_tokens",
        null=True,
        blank=True,
    )

    used_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    revoked_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    created_at = models.DateTimeField(
        auto_now_add=True,
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["child"],
                condition=Q(status=DiscoveryTokenStatus.ISSUED),
                name="contacts_discoverytoken_issued_child_unique",
            ),
            models.CheckConstraint(
                condition=(
                    (
                        Q(status=DiscoveryTokenStatus.ISSUED)
                        & Q(used_by__isnull=True)
                        & Q(used_at__isnull=True)
                        & Q(revoked_at__isnull=True)
                    )
                    |
                    (
                        Q(status=DiscoveryTokenStatus.USED)
                        & Q(used_by__isnull=False)
                        & Q(used_at__isnull=False)
                        & Q(revoked_at__isnull=True)
                    )
                    |
                    (
                        Q(status=DiscoveryTokenStatus.REVOKED)
                        & Q(used_by__isnull=True)
                        & Q(used_at__isnull=True)
                        & Q(revoked_at__isnull=False)
                    )
                ),
                name="contacts_discoverytoken_state_consistent",
            ),
        ]

    def clean(self):
        super().clean()

        errors = {}

        if (
            self.child_id is not None
            and self.child.user_type != UserType.CHILD
        ):
            errors["child"] = (
                "ContactDiscoveryToken solo puede pertenecer "
                "a una cuenta infantil."
            )

        if (
            self.used_by_id is not None
            and self.used_by.user_type != UserType.CHILD
        ):
            errors["used_by"] = (
                "ContactDiscoveryToken solo puede ser utilizado "
                "por una cuenta infantil."
            )

        if errors:
            raise ValidationError(errors)

    def __str__(self):
        return f"Token de @{self.child.alias} ({self.status})"


class ContactRequest(models.Model):
    """
    Solicitud de contacto entre dos identidades CHILD.

    La solicitud expresa intención de contacto, pero no habilita
    comunicación hasta obtener las dos aprobaciones parentales.
    """

    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False,
    )

    pair = models.ForeignKey(
        ContactPair,
        on_delete=models.PROTECT,
        related_name="contact_requests",
    )

    requester = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="sent_contact_requests",
    )

    target = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="received_contact_requests",
    )

    discovery_method = models.CharField(
        max_length=10,
        choices=DiscoveryMethod.choices,
    )

    discovery_token = models.OneToOneField(
        ContactDiscoveryToken,
        on_delete=models.PROTECT,
        related_name="contact_request",
        null=True,
        blank=True,
    )

    status = models.CharField(
        max_length=10,
        choices=ContactRequestStatus.choices,
        default=ContactRequestStatus.PENDING,
    )

    resolved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="resolved_contact_requests",
        null=True,
        blank=True,
    )

    resolved_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    created_at = models.DateTimeField(
        auto_now_add=True,
    )

    updated_at = models.DateTimeField(
        auto_now=True,
    )

    class Meta:
        indexes = [
            models.Index(
                fields=["requester", "status"],
                name="contacts_req_req_status_idx",
            ),
            models.Index(
                fields=["target", "status"],
                name="contacts_req_tgt_status_idx",
            ),
            models.Index(
                fields=["pair", "status"],
                name="contacts_req_pair_status_idx",
            ),
        ]

        constraints = [
            models.CheckConstraint(
                condition=~Q(requester=F("target")),
                name="contacts_request_distinct_children",
            ),
            models.UniqueConstraint(
                fields=["pair"],
                condition=Q(status=ContactRequestStatus.PENDING),
                name="contacts_request_pending_pair_unique",
            ),
            models.CheckConstraint(
                condition=(
                    (
                        Q(status=ContactRequestStatus.PENDING)
                        & Q(resolved_by__isnull=True)
                        & Q(resolved_at__isnull=True)
                    )
                    |
                    (
                        Q(
                            status__in=[
                                ContactRequestStatus.APPROVED,
                                ContactRequestStatus.REJECTED,
                                ContactRequestStatus.CANCELLED,
                            ]
                        )
                        & Q(resolved_by__isnull=False)
                        & Q(resolved_at__isnull=False)
                    )
                ),
                name="contacts_request_resolution_consistent",
            ),
            models.CheckConstraint(
                condition=(
                    (
                        Q(discovery_method=DiscoveryMethod.ALIAS)
                        & Q(discovery_token__isnull=True)
                    )
                    |
                    (
                        Q(discovery_method=DiscoveryMethod.QR)
                        & Q(discovery_token__isnull=False)
                    )
                ),
                name="contacts_request_discovery_consistent",
            ),
        ]

    def clean(self):
        super().clean()

        errors = {}

        if (
            self.requester_id is not None
            and self.requester.user_type != UserType.CHILD
        ):
            errors["requester"] = (
                "ContactRequest solo puede ser iniciada "
                "por una cuenta infantil."
            )

        if (
            self.target_id is not None
            and self.target.user_type != UserType.CHILD
        ):
            errors["target"] = (
                "ContactRequest solo puede dirigirse "
                "a una cuenta infantil."
            )

        if (
            self.pair_id is not None
            and self.requester_id is not None
            and self.target_id is not None
            and {
                self.requester_id,
                self.target_id,
            }
            != {
                self.pair.child_a_id,
                self.pair.child_b_id,
            }
        ):
            errors["pair"] = (
                "El ContactPair debe corresponder exactamente "
                "al requester y target de la solicitud."
            )

        if errors:
            raise ValidationError(errors)

    def __str__(self):
        return (
            f"{self.requester} → {self.target} "
            f"({self.status})"
        )


class ContactApproval(models.Model):
    """
    Decisión parental correspondiente a uno de los dos lados
    de una ContactRequest.
    """

    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False,
    )

    contact_request = models.ForeignKey(
        ContactRequest,
        on_delete=models.CASCADE,
        related_name="approvals",
    )

    child = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="contact_approvals",
    )

    decision = models.CharField(
        max_length=10,
        choices=ContactApprovalDecision.choices,
        default=ContactApprovalDecision.PENDING,
    )

    decided_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="decided_contact_approvals",
        null=True,
        blank=True,
    )

    decided_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    created_at = models.DateTimeField(
        auto_now_add=True,
    )

    updated_at = models.DateTimeField(
        auto_now=True,
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["contact_request", "child"],
                name="contacts_approval_request_child_unique",
            ),
            models.CheckConstraint(
                condition=(
                    (
                        Q(decision=ContactApprovalDecision.PENDING)
                        & Q(decided_by__isnull=True)
                        & Q(decided_at__isnull=True)
                    )
                    |
                    (
                        Q(
                            decision__in=[
                                ContactApprovalDecision.APPROVED,
                                ContactApprovalDecision.REJECTED,
                            ]
                        )
                        & Q(decided_by__isnull=False)
                        & Q(decided_at__isnull=False)
                    )
                ),
                name="contacts_approval_decision_consistent",
            ),
        ]

    def clean(self):
        super().clean()

        errors = {}

        if (
            self.child_id is not None
            and self.child.user_type != UserType.CHILD
        ):
            errors["child"] = (
                "ContactApproval debe corresponder "
                "a una cuenta infantil."
            )

        if (
            self.decided_by_id is not None
            and self.decided_by.user_type != UserType.ADULT
        ):
            errors["decided_by"] = (
                "Una decisión parental debe ser realizada "
                "por una cuenta adulta."
            )

        if (
            self.contact_request_id is not None
            and self.child_id is not None
            and self.child_id
            not in {
                self.contact_request.requester_id,
                self.contact_request.target_id,
            }
        ):
            errors["child"] = (
                "El CHILD de ContactApproval debe pertenecer "
                "a la ContactRequest."
            )

        if errors:
            raise ValidationError(errors)

    def __str__(self):
        return (
            f"Approval {self.child} "
            f"({self.decision})"
        )


class ContactRelationshipStatus(models.TextChoices):
    ACTIVE = "ACTIVE", "Activa"
    REVOKED = "REVOKED", "Revocada"


class ContactBlockStatus(models.TextChoices):
    ACTIVE = "ACTIVE", "Activo"
    RESOLVED = "RESOLVED", "Resuelto"


class ContactBlockReason(models.TextChoices):
    NOT_SPECIFIED = "NOT_SPECIFIED", "Sin especificar"
    UNCOMFORTABLE = "UNCOMFORTABLE", "Me hace sentir incómodo"
    INAPPROPRIATE_BEHAVIOR = (
        "INAPPROPRIATE_BEHAVIOR",
        "Comportamiento inapropiado",
    )
    DO_NOT_KNOW_PERSON = (
        "DO_NOT_KNOW_PERSON",
        "No conozco a esta persona",
    )
    NO_LONGER_WANT_CONTACT = (
        "NO_LONGER_WANT_CONTACT",
        "Ya no quiero tener contacto",
    )
    OTHER = "OTHER", "Otro"


class ContactRelationship(models.Model):
    """
    Relación de contacto autorizada entre dos CHILD.

    Solo puede originarse a partir de una ContactRequest APPROVED.
    La relación es simétrica y su existencia no implica por sí sola
    que la comunicación esté actualmente habilitada: un ContactBlock
    activo puede impedirla.
    """

    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False,
    )

    pair = models.ForeignKey(
        ContactPair,
        on_delete=models.PROTECT,
        related_name="contact_relationships",
    )

    source_request = models.OneToOneField(
        ContactRequest,
        on_delete=models.PROTECT,
        related_name="contact_relationship",
    )

    status = models.CharField(
        max_length=10,
        choices=ContactRelationshipStatus.choices,
        default=ContactRelationshipStatus.ACTIVE,
    )

    revoked_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="revoked_contact_relationships",
        null=True,
        blank=True,
    )

    revoked_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    created_at = models.DateTimeField(
        auto_now_add=True,
    )

    updated_at = models.DateTimeField(
        auto_now=True,
    )

    class Meta:
        indexes = [
            models.Index(
                fields=["pair", "status"],
                name="contacts_rel_pair_stat_idx",
            ),
        ]

        constraints = [
            models.UniqueConstraint(
                fields=["pair"],
                condition=Q(status=ContactRelationshipStatus.ACTIVE),
                name="contacts_relationship_active_pair_unique",
            ),
            models.CheckConstraint(
                condition=(
                    (
                        Q(status=ContactRelationshipStatus.ACTIVE)
                        & Q(revoked_by__isnull=True)
                        & Q(revoked_at__isnull=True)
                    )
                    |
                    (
                        Q(status=ContactRelationshipStatus.REVOKED)
                        & Q(revoked_by__isnull=False)
                        & Q(revoked_at__isnull=False)
                    )
                ),
                name="contacts_relationship_state_consistent",
            ),
        ]

    def clean(self):
        super().clean()

        errors = {}

        if (
            self.source_request_id is not None
            and self.pair_id is not None
            and self.source_request.pair_id != self.pair_id
        ):
            errors["source_request"] = (
                "La ContactRequest debe pertenecer al mismo ContactPair."
            )

        if (
            self.source_request_id is not None
            and self.source_request.status != ContactRequestStatus.APPROVED
        ):
            errors["source_request"] = (
                "Una ContactRelationship solo puede originarse "
                "desde una ContactRequest aprobada."
            )

        if (
            self.revoked_by_id is not None
            and self.revoked_by.user_type != UserType.ADULT
        ):
            errors["revoked_by"] = (
                "La revocación debe ser realizada por una cuenta adulta."
            )

        if errors:
            raise ValidationError(errors)

    def __str__(self):
        return (
            f"{self.pair.child_a} ↔ {self.pair.child_b} "
            f"({self.status})"
        )


class ContactBlock(models.Model):
    """
    Bloqueo direccional iniciado por un CHILD sobre un contacto.

    Aunque el registro sea direccional, cualquier bloqueo ACTIVE
    entre el par impedirá bilateralmente la comunicación.
    """

    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False,
    )

    pair = models.ForeignKey(
        ContactPair,
        on_delete=models.PROTECT,
        related_name="contact_blocks",
    )

    origin_relationship = models.ForeignKey(
        ContactRelationship,
        on_delete=models.PROTECT,
        related_name="blocks",
    )

    blocker = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="contact_blocks_created",
    )

    blocked = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="contact_blocks_received",
    )

    reason = models.CharField(
        max_length=32,
        choices=ContactBlockReason.choices,
        default=ContactBlockReason.NOT_SPECIFIED,
    )

    status = models.CharField(
        max_length=10,
        choices=ContactBlockStatus.choices,
        default=ContactBlockStatus.ACTIVE,
    )

    resolved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="resolved_contact_blocks",
        null=True,
        blank=True,
    )

    resolved_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    created_at = models.DateTimeField(
        auto_now_add=True,
    )

    updated_at = models.DateTimeField(
        auto_now=True,
    )

    class Meta:
        indexes = [
            models.Index(
                fields=["pair", "status"],
                name="contacts_blk_pair_stat_idx",
            ),
            models.Index(
                fields=["blocker", "status"],
                name="contacts_blk_blocker_stat_idx",
            ),
        ]

        constraints = [
            models.CheckConstraint(
                condition=~Q(blocker=F("blocked")),
                name="contacts_block_distinct_children",
            ),
            models.UniqueConstraint(
                fields=["blocker", "blocked"],
                condition=Q(status=ContactBlockStatus.ACTIVE),
                name="contacts_block_active_direction_unique",
            ),
            models.CheckConstraint(
                condition=(
                    (
                        Q(status=ContactBlockStatus.ACTIVE)
                        & Q(resolved_by__isnull=True)
                        & Q(resolved_at__isnull=True)
                    )
                    |
                    (
                        Q(status=ContactBlockStatus.RESOLVED)
                        & Q(resolved_by__isnull=False)
                        & Q(resolved_at__isnull=False)
                    )
                ),
                name="contacts_block_state_consistent",
            ),
        ]

    def clean(self):
        super().clean()

        errors = {}

        if (
            self.blocker_id is not None
            and self.blocker.user_type != UserType.CHILD
        ):
            errors["blocker"] = (
                "ContactBlock solo puede ser iniciado "
                "por una cuenta infantil."
            )

        if (
            self.blocked_id is not None
            and self.blocked.user_type != UserType.CHILD
        ):
            errors["blocked"] = (
                "ContactBlock solo puede dirigirse "
                "a una cuenta infantil."
            )

        if (
            self.pair_id is not None
            and self.blocker_id is not None
            and self.blocked_id is not None
            and {
                self.blocker_id,
                self.blocked_id,
            }
            != {
                self.pair.child_a_id,
                self.pair.child_b_id,
            }
        ):
            errors["pair"] = (
                "El ContactPair debe corresponder exactamente "
                "al blocker y blocked."
            )

        if (
            self.origin_relationship_id is not None
            and self.pair_id is not None
            and self.origin_relationship.pair_id != self.pair_id
        ):
            errors["origin_relationship"] = (
                "La ContactRelationship debe pertenecer "
                "al mismo ContactPair."
            )

        if (
            self.resolved_by_id is not None
            and self.resolved_by.user_type != UserType.ADULT
        ):
            errors["resolved_by"] = (
                "La resolución del bloqueo debe ser realizada "
                "por una cuenta adulta."
            )

        if errors:
            raise ValidationError(errors)

    def __str__(self):
        return (
            f"{self.blocker} bloqueó a {self.blocked} "
            f"({self.status})"
        )

# Modelos de autorizacion adulto-menor de M4.5.
# Django debe registrarlos al cargar modules.contacts.models.
from .adult_models import (  # noqa: E402,F401
    AdultContactRequest,
    AdultContactApproval,
    AdultContactRelationship,
    AdultContactSuspension,
    AdultCommunicationRestriction,
    AdultContactOperation,
)
