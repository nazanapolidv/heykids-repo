import uuid

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import F, Q

from modules.accounts.models import UserType


class AdultContactRequestOperation(models.TextChoices):
    ADD = "ADD", "Incorporar adulto"
    REVOKE = "REVOKE", "Revocar autorizacion"
    REACTIVATE = "REACTIVATE", "Reactivar autorizacion"


class AdultContactRequestStatus(models.TextChoices):
    PENDING = "PENDING", "Pendiente"
    APPROVED = "APPROVED", "Aprobada"
    REJECTED = "REJECTED", "Rechazada"
    CANCELLED = "CANCELLED", "Cancelada"


class AdultInvitationDecision(models.TextChoices):
    NOT_REQUIRED = "NOT_REQUIRED", "No requerida"
    PENDING = "PENDING", "Pendiente"
    ACCEPTED = "ACCEPTED", "Aceptada"
    REJECTED = "REJECTED", "Rechazada"


class AdultContactApprovalDecision(models.TextChoices):
    APPROVED = "APPROVED", "Aprobada"
    REJECTED = "REJECTED", "Rechazada"


class AdultContactRelationshipStatus(models.TextChoices):
    ACTIVE = "ACTIVE", "Activa"
    SUSPENDED = "SUSPENDED", "Suspendida"
    REVOKED = "REVOKED", "Revocada"


class AdultContactRequest(models.Model):
    """
    Procedimiento administrativo de autorizacion adulto-menor.

    ADD crea una nueva relacion despues de completar
    las aprobaciones y la aceptacion del adulto.

    REVOKE y REACTIVATE operan sobre una relacion
    de contacto existente.

    Los estados de la solicitud no sustituyen el
    estado de la autorizacion efectiva.
    """

    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False,
    )

    # Contexto familiar de origen del procedimiento.
    #
    # Durante la migracion inicial se permite NULL
    # exclusivamente por compatibilidad historica.
    #
    # Los nuevos servicios administrativos deberan
    # persistir siempre una familia de origen valida.

    family = models.ForeignKey(
        "families.Family",
        on_delete=models.PROTECT,
        related_name="adult_contact_requests",
        null=True,
        blank=True,
    )

    child = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="adult_contact_requests_as_child",
    )

    adult = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="adult_contact_requests_as_adult",
    )

    relationship = models.ForeignKey(
        "contacts.AdultContactRelationship",
        on_delete=models.PROTECT,
        related_name="administrative_requests",
        null=True,
        blank=True,
    )

    requested_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="adult_contact_requests_created",
    )

    operation = models.CharField(
        max_length=12,
        choices=AdultContactRequestOperation.choices,
    )

    status = models.CharField(
        max_length=12,
        choices=AdultContactRequestStatus.choices,
        default=AdultContactRequestStatus.PENDING,
    )

    adult_decision = models.CharField(
        max_length=16,
        choices=AdultInvitationDecision.choices,
        default=AdultInvitationDecision.NOT_REQUIRED,
    )

    adult_decided_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    created_at = models.DateTimeField(
        auto_now_add=True,
    )

    updated_at = models.DateTimeField(
        auto_now=True,
    )

    resolved_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    class Meta:
        indexes = [
            models.Index(
                fields=["child", "status"],
                name="contacts_adreq_child_stat_idx",
            ),
            models.Index(
                fields=["adult", "status"],
                name="contacts_adreq_adult_stat_idx",
            ),
        ]

        constraints = [
            models.CheckConstraint(
                condition=~Q(child=F("adult")),
                name="contacts_adreq_distinct_users",
            ),

            models.CheckConstraint(
                condition=(
                    (
                        Q(
                            operation=AdultContactRequestOperation.ADD,
                            relationship__isnull=True,
                        )
                        |
                        (
                            Q(
                                operation__in=[
                                    AdultContactRequestOperation.REVOKE,
                                    AdultContactRequestOperation.REACTIVATE,
                                ],
                            )
                            & Q(relationship__isnull=False)
                        )
                    )
                ),
                name="contacts_adreq_rel_operation",
            ),

            models.CheckConstraint(
                condition=(
                    (
                        Q(status=AdultContactRequestStatus.PENDING)
                        & Q(resolved_at__isnull=True)
                    )
                    |
                    (
                        Q(
                            status__in=[
                                AdultContactRequestStatus.APPROVED,
                                AdultContactRequestStatus.REJECTED,
                                AdultContactRequestStatus.CANCELLED,
                            ],
                        )
                        & Q(resolved_at__isnull=False)
                    )
                ),
                name="contacts_adreq_resolution",
            ),

            models.CheckConstraint(
                condition=(
                    (
                        Q(
                            operation=AdultContactRequestOperation.ADD,
                            adult_decision__in=[
                                AdultInvitationDecision.PENDING,
                                AdultInvitationDecision.ACCEPTED,
                                AdultInvitationDecision.REJECTED,
                            ],
                        )
                    )
                    |
                    (
                        Q(
                            operation__in=[
                                AdultContactRequestOperation.REVOKE,
                                AdultContactRequestOperation.REACTIVATE,
                            ],
                            adult_decision=AdultInvitationDecision.NOT_REQUIRED,
                        )
                        & Q(adult_decided_at__isnull=True)
                    )
                ),
                name="contacts_adreq_invitation",
            ),

            models.CheckConstraint(
                condition=(
                    (
                        Q(
                            adult_decision__in=[
                                AdultInvitationDecision.NOT_REQUIRED,
                                AdultInvitationDecision.PENDING,
                            ],
                        )
                        & Q(adult_decided_at__isnull=True)
                    )
                    |
                    (
                        Q(
                            adult_decision__in=[
                                AdultInvitationDecision.ACCEPTED,
                                AdultInvitationDecision.REJECTED,
                            ],
                        )
                        & Q(adult_decided_at__isnull=False)
                    )
                ),
                name="contacts_adreq_decision_time",
            ),

            models.UniqueConstraint(
                fields=["child", "adult"],
                condition=Q(
                    operation=AdultContactRequestOperation.ADD,
                    status=AdultContactRequestStatus.PENDING,
                ),
                name="contacts_adreq_pending_add",
            ),

            models.UniqueConstraint(
                fields=["relationship"],
                condition=Q(
                    status=AdultContactRequestStatus.PENDING,
                    relationship__isnull=False,
                ),
                name="contacts_adreq_pending_rel",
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
                "La solicitud debe corresponder a un menor."
            )

        if (
            self.adult_id is not None
            and self.adult.user_type != UserType.ADULT
        ):
            errors["adult"] = (
                "El contacto debe corresponder a un adulto."
            )

        if (
            self.requested_by_id is not None
            and self.requested_by.user_type != UserType.ADULT
        ):
            errors["requested_by"] = (
                "La solicitud administrativa requiere "
                "una cuenta adulta."
            )

        if self.operation == AdultContactRequestOperation.ADD:
            if self.relationship_id is not None:
                errors["relationship"] = (
                    "ADD no debe reutilizar una relacion anterior."
                )

        elif self.operation in (
            AdultContactRequestOperation.REVOKE,
            AdultContactRequestOperation.REACTIVATE,
        ):
            if self.relationship_id is None:
                errors["relationship"] = (
                    "La operacion requiere una relacion existente."
                )

        if (
            self.relationship_id is not None
            and self.child_id is not None
            and self.adult_id is not None
            and (
                self.relationship.child_id != self.child_id
                or self.relationship.adult_id != self.adult_id
            )
        ):
            errors["relationship"] = (
                "La relacion debe corresponder a la misma "
                "pareja menor-adulto."
            )

        if errors:
            raise ValidationError(errors)


class AdultContactApproval(models.Model):
    """
    Decision individual de un tutor sobre una solicitud.

    Conserva la identidad de la relacion de tutela
    utilizada al momento de registrar la decision.

    La aprobacion historica no concede autoridad
    permanente sobre el menor.
    """

    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False,
    )

    request = models.ForeignKey(
        "contacts.AdultContactRequest",
        on_delete=models.PROTECT,
        related_name="guardian_approvals",
    )

    guardian = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="adult_contact_approvals",
    )

    guardian_relationship = models.ForeignKey(
        "families.GuardianRelationship",
        on_delete=models.PROTECT,
        related_name="adult_contact_approvals",
    )

    # Snapshot inmutable del rol al registrar la decision.
    # NULL conserva historicos anteriores: nunca cuentan para activar ADD.
    guardian_role_at_decision = models.CharField(
        max_length=10,
        choices=[("PRIMARY", "Principal"), ("SECONDARY", "Secundario")],
        null=True,
        blank=True,
    )

    decision = models.CharField(
        max_length=12,
        choices=AdultContactApprovalDecision.choices,
    )

    decided_at = models.DateTimeField(
        auto_now_add=True,
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["request", "guardian_relationship"],
                name="contacts_adapproval_req_guard",
            ),
        ]

    def clean(self):
        super().clean()

        errors = {}

        if (
            self.guardian_id is not None
            and self.guardian.user_type != UserType.ADULT
        ):
            errors["guardian"] = (
                "La aprobacion debe ser emitida "
                "por una cuenta adulta."
            )

        if (
            self.guardian_relationship_id is not None
            and self.guardian_id is not None
            and (
                self.guardian_relationship.guardian_id
                != self.guardian_id
            )
        ):
            errors["guardian_relationship"] = (
                "La relacion de tutela debe pertenecer "
                "al tutor que registra la decision."
            )

        if (
            self.guardian_relationship_id is not None
            and self.request_id is not None
            and (
                self.guardian_relationship.child_id
                != self.request.child_id
            )
        ):
            errors["guardian_relationship"] = (
                "La tutela debe corresponder al menor "
                "de la solicitud."
            )

        if errors:
            raise ValidationError(errors)


class AdultContactRelationship(models.Model):
    """
    Autorizacion historica de comunicacion adulto-menor.

    Una relacion revocada no puede reutilizarse
    para una nueva incorporacion.

    La conversacion de Messaging conserva una
    identidad independiente de esta autorizacion.
    """

    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False,
    )

    child = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="adult_contact_relationships_as_child",
    )

    adult = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="adult_contact_relationships_as_adult",
    )

    source_request = models.ForeignKey(
        "contacts.AdultContactRequest",
        on_delete=models.PROTECT,
        related_name="created_relationships",
    )

    status = models.CharField(
        max_length=12,
        choices=AdultContactRelationshipStatus.choices,
        default=AdultContactRelationshipStatus.ACTIVE,
    )

    created_at = models.DateTimeField(
        auto_now_add=True,
    )

    updated_at = models.DateTimeField(
        auto_now=True,
    )

    revoked_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    class Meta:
        indexes = [
            models.Index(
                fields=["child", "status"],
                name="contacts_adrel_child_stat_idx",
            ),
        ]

        constraints = [
            models.CheckConstraint(
                condition=~Q(child=F("adult")),
                name="contacts_adrel_distinct_users",
            ),

            models.UniqueConstraint(
                fields=["child", "adult"],
                condition=Q(
                    status__in=[
                        AdultContactRelationshipStatus.ACTIVE,
                        AdultContactRelationshipStatus.SUSPENDED,
                    ],
                ),
                name="contacts_adrel_live_pair",
            ),
            models.UniqueConstraint(
                fields=["source_request"],
                name="contacts_adrel_source_req_unique",
            ),

            models.CheckConstraint(
                condition=(
                    (
                        Q(
                            status__in=[
                                AdultContactRelationshipStatus.ACTIVE,
                                AdultContactRelationshipStatus.SUSPENDED,
                            ],
                        )
                        & Q(revoked_at__isnull=True)
                    )
                    |
                    (
                        Q(
                            status=AdultContactRelationshipStatus.REVOKED,
                        )
                        & Q(revoked_at__isnull=False)
                    )
                ),
                name="contacts_adrel_revoked_time",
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
                "La relacion debe corresponder a un menor."
            )

        if (
            self.adult_id is not None
            and self.adult.user_type != UserType.ADULT
        ):
            errors["adult"] = (
                "La relacion debe corresponder a un adulto."
            )

        if self.source_request_id is not None:
            source = self.source_request

            if source.operation != AdultContactRequestOperation.ADD:
                errors["source_request"] = (
                    "La relacion debe originarse mediante ADD."
                )

            if source.status != AdultContactRequestStatus.APPROVED:
                errors["source_request"] = (
                    "La solicitud de origen debe estar aprobada."
                )

            if (
                source.child_id != self.child_id
                or source.adult_id != self.adult_id
            ):
                errors["source_request"] = (
                    "La solicitud de origen debe corresponder "
                    "a la misma pareja menor-adulto."
                )

        if errors:
            raise ValidationError(errors)


class AdultContactSuspensionReason(models.TextChoices):
    INDIVIDUAL = "INDIVIDUAL", "Suspension preventiva"
    REVOKE_REQUEST = "REVOKE_REQUEST", "Solicitud de revocacion"
    GUARDIAN_REVOCATION = (
        "GUARDIAN_REVOCATION",
        "Revocacion extraordinaria de tutela",
    )


class AdultContactSuspensionResolution(models.TextChoices):
    REACTIVATED = "REACTIVATED", "Reactivada"
    REVOKED = "REVOKED", "Revocada"


class AdultContactSuspension(models.Model):
    """
    Episodio historico de suspension preventiva.

    Una relacion puede conservar varios episodios
    historicos, pero solo uno puede permanecer abierto.

    Una intervencion adicional sobre un episodio
    abierto se registra mediante Audit.
    """

    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False,
    )

    relationship = models.ForeignKey(
        "contacts.AdultContactRelationship",
        on_delete=models.PROTECT,
        related_name="suspension_episodes",
    )

    suspended_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="adult_contact_suspensions_created",
    )

    reason = models.CharField(
        max_length=32,
        choices=AdultContactSuspensionReason.choices,
    )

    created_at = models.DateTimeField(
        auto_now_add=True,
    )

    resolved_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    resolution = models.CharField(
        max_length=16,
        choices=AdultContactSuspensionResolution.choices,
        null=True,
        blank=True,
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["relationship"],
                condition=Q(resolved_at__isnull=True),
                name="contacts_adsusp_open_rel",
            ),

            models.CheckConstraint(
                condition=(
                    (
                        Q(resolved_at__isnull=True)
                        & Q(resolution__isnull=True)
                    )
                    |
                    (
                        Q(resolved_at__isnull=False)
                        & Q(
                            resolution__in=[
                                AdultContactSuspensionResolution.REACTIVATED,
                                AdultContactSuspensionResolution.REVOKED,
                            ],
                        )
                    )
                ),
                name="contacts_adsusp_resolution",
            ),
        ]

    def clean(self):
        super().clean()

        errors = {}

        if (
            self.suspended_by_id is not None
            and self.suspended_by.user_type != UserType.ADULT
        ):
            errors["suspended_by"] = (
                "La suspension debe ser iniciada "
                "por una cuenta adulta autorizada."
            )

        if errors:
            raise ValidationError(errors)


class AdultCommunicationRestriction(models.Model):
    """
    Restriccion persistente sobre una pareja menor-adulto.

    Se origina mediante la revocacion definitiva
    de una autorizacion de contacto.

    Impide que una tutela paralela permita eludir
    el bloqueo de comunicacion.
    """

    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False,
    )

    child = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="adult_communication_restrictions_as_child",
    )

    adult = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="adult_communication_restrictions_as_adult",
    )

    source_relationship = models.ForeignKey(
        "contacts.AdultContactRelationship",
        on_delete=models.PROTECT,
        related_name="persistent_restrictions",
    )

    created_at = models.DateTimeField(
        auto_now_add=True,
    )

    resolved_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    resolved_by_request = models.ForeignKey(
        "contacts.AdultContactRequest",
        on_delete=models.PROTECT,
        related_name="resolved_communication_restrictions",
        null=True,
        blank=True,
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["child", "adult"],
                condition=Q(resolved_at__isnull=True),
                name="contacts_adrestr_open_pair",
            ),

            models.CheckConstraint(
                condition=(
                    (
                        Q(resolved_at__isnull=True)
                        & Q(resolved_by_request__isnull=True)
                    )
                    |
                    (
                        Q(resolved_at__isnull=False)
                        & Q(resolved_by_request__isnull=False)
                    )
                ),
                name="contacts_adrestr_resolution",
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
                "La restriccion debe corresponder a un menor."
            )

        if (
            self.adult_id is not None
            and self.adult.user_type != UserType.ADULT
        ):
            errors["adult"] = (
                "La restriccion debe corresponder a un adulto."
            )

        if (
            self.source_relationship_id is not None
            and self.child_id is not None
            and self.adult_id is not None
        ):
            source = self.source_relationship

            if (
                source.child_id != self.child_id
                or source.adult_id != self.adult_id
            ):
                errors["source_relationship"] = (
                    "La autorizacion de origen debe "
                    "corresponder a la misma pareja."
                )

        if self.resolved_by_request_id is not None:
            request = self.resolved_by_request

            if request.operation != AdultContactRequestOperation.ADD:
                errors["resolved_by_request"] = (
                    "La restriccion solo puede resolverse "
                    "mediante una nueva incorporacion."
                )

            elif request.status != AdultContactRequestStatus.APPROVED:
                errors["resolved_by_request"] = (
                    "La solicitud de incorporacion "
                    "debe estar aprobada."
                )

            if (
                self.child_id is not None
                and self.adult_id is not None
                and (
                    request.child_id != self.child_id
                    or request.adult_id != self.adult_id
                )
            ):
                errors["resolved_by_request"] = (
                    "La solicitud debe corresponder "
                    "a la misma pareja menor-adulto."
                )

        if errors:
            raise ValidationError(errors)


class AdultContactOperationStatus(models.TextChoices):
    PENDING = "PENDING", "Pendiente"
    COMPLETED = "COMPLETED", "Completada"


class AdultContactOperation(models.Model):
    """
    Registro durable de idempotencia administrativa.

    El identificador es proporcionado por el cliente.
    Una operacion nueva debe utilizar un UUID nuevo.

    El servicio transaccional debe conservar el
    resultado confirmado sin repetir sus efectos.
    """

    id = models.UUIDField(
        primary_key=True,
        editable=False,
    )

    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="adult_contact_operations_performed",
    )

    child = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="adult_contact_operations_as_child",
    )

    adult = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="adult_contact_operations_as_adult",
    )

    operation_type = models.CharField(
        max_length=64,
    )

    request_fingerprint = models.CharField(
        max_length=64,
    )

    status = models.CharField(
        max_length=16,
        choices=AdultContactOperationStatus.choices,
        default=AdultContactOperationStatus.PENDING,
    )

    result_reference = models.UUIDField(
        null=True,
        blank=True,
    )

    created_at = models.DateTimeField(
        auto_now_add=True,
    )

    completed_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    class Meta:
        indexes = [
            models.Index(
                fields=["actor", "created_at"],
                name="contacts_adop_actor_created",
            ),
        ]

        constraints = [
            models.CheckConstraint(
                condition=(
                    (
                        Q(status=AdultContactOperationStatus.PENDING)
                        & Q(completed_at__isnull=True)
                    )
                    |
                    (
                        Q(status=AdultContactOperationStatus.COMPLETED)
                        & Q(completed_at__isnull=False)
                    )
                ),
                name="contacts_adop_status_time",
            ),
        ]

    def clean(self):
        super().clean()

        errors = {}

        if self.pk is None:
            errors["id"] = (
                "El identificador de operacion "
                "debe ser proporcionado por el cliente."
            )

        if (
            self.actor_id is not None
            and self.actor.user_type != UserType.ADULT
        ):
            errors["actor"] = (
                "La operacion administrativa requiere "
                "una cuenta adulta."
            )

        if (
            self.child_id is not None
            and self.child.user_type != UserType.CHILD
        ):
            errors["child"] = (
                "La operacion debe corresponder a un menor."
            )

        if (
            self.adult_id is not None
            and self.adult.user_type != UserType.ADULT
        ):
            errors["adult"] = (
                "La operacion debe corresponder "
                "a un contacto adulto."
            )

        if errors:
            raise ValidationError(errors)
