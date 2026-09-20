import uuid

from django.conf import settings
from django.db import models
from django.db.models import Q


class FamilyStatus(models.TextChoices):
    ACTIVE = "ACTIVE", "Activa"
    ARCHIVED = "ARCHIVED", "Archivada"

class MembershipStatus(models.TextChoices):
    ACTIVE = "ACTIVE", "Activa"
    REMOVED = "REMOVED", "Removida"

class GuardianRole(models.TextChoices):
    PRIMARY = "PRIMARY", "Principal"
    SECONDARY = "SECONDARY", "Secundario"


class RelationshipStatus(models.TextChoices):
    ACTIVE = "ACTIVE", "Activa"
    REVOKED = "REVOKED", "Revocada"

class InvitationStatus(models.TextChoices):
    PENDING = "PENDING", "Pendiente"
    ACCEPTED = "ACCEPTED", "Aceptada"
    REJECTED = "REJECTED", "Rechazada"
    CANCELLED = "CANCELLED", "Cancelada"
    EXPIRED = "EXPIRED", "Expirada"

class Family(models.Model):
    """
    Unidad lógica de administración, supervisión y seguridad de HeyKids.
    """

    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False,
    )

    name = models.CharField(
        max_length=100,
    )

    status = models.CharField(
        max_length=10,
        choices=FamilyStatus.choices,
        default=FamilyStatus.ACTIVE,
    )

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="created_families",
    )

    archived_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="archived_families",
        null=True,
        blank=True,
    )

    created_at = models.DateTimeField(
        auto_now_add=True,
    )

    updated_at = models.DateTimeField(
        auto_now=True,
    )

    archived_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=(
                    (
                        Q(status=FamilyStatus.ACTIVE)
                        & Q(archived_by__isnull=True)
                        & Q(archived_at__isnull=True)
                    )
                    |
                    (
                        Q(status=FamilyStatus.ARCHIVED)
                        & Q(archived_by__isnull=False)
                        & Q(archived_at__isnull=False)
                    )
                ),
                name="families_family_archive_state_consistent",
            ),
        ]

    def __str__(self):
        return self.name

class FamilyMembership(models.Model):
    """
    Pertenencia de un usuario a una unidad familiar.

    No representa por sí misma autoridad de tutela sobre menores.
    """

    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False,
    )

    family = models.ForeignKey(
        Family,
        on_delete=models.PROTECT,
        related_name="memberships",
    )

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="family_memberships",
    )

    status = models.CharField(
        max_length=10,
        choices=MembershipStatus.choices,
        default=MembershipStatus.ACTIVE,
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
                fields=["family", "user"],
                name="families_membership_family_user_unique",
            ),
        ]

    def __str__(self):
        return f"{self.user} en {self.family}"

class GuardianRelationship(models.Model):
    """
    Relación de tutela entre un adulto y un menor dentro de una Family.

    PRIMARY y SECONDARY son roles contextuales al par guardian-child,
    no roles globales dentro de la Family.
    """

    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False,
    )

    family = models.ForeignKey(
        Family,
        on_delete=models.PROTECT,
        related_name="guardian_relationships",
    )

    guardian = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="guardian_relationships",
    )

    child = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="guardian_relationships_as_child",
    )

    role = models.CharField(
        max_length=10,
        choices=GuardianRole.choices,
    )

    status = models.CharField(
        max_length=10,
        choices=RelationshipStatus.choices,
        default=RelationshipStatus.ACTIVE,
    )

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="created_guardian_relationships",
    )

    revoked_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="revoked_guardian_relationships",
        null=True,
        blank=True,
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
        constraints = [
            models.UniqueConstraint(
                fields=["family", "guardian", "child"],
                condition=Q(status=RelationshipStatus.ACTIVE),
                name="families_guardianrelation_active_unique",
            ),
            models.UniqueConstraint(
                fields=["family", "child"],
                condition=Q(
                    status=RelationshipStatus.ACTIVE,
                    role=GuardianRole.PRIMARY,
                ),
                name="families_guardianrelation_primary_unique",
            ),
            models.CheckConstraint(
                condition=~Q(guardian=models.F("child")),
                name="families_guardianrelation_distinct_users",
            ),
            models.CheckConstraint(
                condition=(
                    (
                        Q(status=RelationshipStatus.ACTIVE)
                        & Q(revoked_by__isnull=True)
                        & Q(revoked_at__isnull=True)
                    )
                    |
                    (
                        Q(status=RelationshipStatus.REVOKED)
                        & Q(revoked_by__isnull=False)
                        & Q(revoked_at__isnull=False)
                    )
                ),
                name="families_guardianrelation_revoke_consistent",
            ),
        ]

    def __str__(self):
        return (
            f"{self.guardian} → {self.child} "
            f"({self.role}, {self.status})"
        )

class GuardianInvitation(models.Model):
    """
    Invitación para incorporar a un adulto como tutor secundario
    de un menor dentro de una Family.
    """

    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False,
    )

    family = models.ForeignKey(
        Family,
        on_delete=models.PROTECT,
        related_name="guardian_invitations",
    )

    child = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="guardian_invitations_as_child",
    )

    invited_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="sent_guardian_invitations",
    )

    invitee = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="received_guardian_invitations",
    )

    status = models.CharField(
        max_length=10,
        choices=InvitationStatus.choices,
        default=InvitationStatus.PENDING,
    )

    created_at = models.DateTimeField(
        auto_now_add=True,
    )

    updated_at = models.DateTimeField(
        auto_now=True,
    )

    expires_at = models.DateTimeField()

    resolved_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["family", "child", "invitee"],
                condition=Q(status=InvitationStatus.PENDING),
                name="families_guardianinvitation_pending_unique",
            ),
            models.CheckConstraint(
                condition=~Q(invitee=models.F("invited_by")),
                name="families_guardianinvitation_distinct_users",
            ),
            models.CheckConstraint(
                condition=(
                    (
                        Q(status=InvitationStatus.PENDING)
                        & Q(resolved_at__isnull=True)
                    )
                    |
                    (
                        ~Q(status=InvitationStatus.PENDING)
                        & Q(resolved_at__isnull=False)
                    )
                ),
                name="families_guardianinvitation_resolution_consistent",
            ),
        ]

    def __str__(self):
        return (
            f"Invitación {self.invitee} para {self.child} "
            f"({self.status})"
        )

class GuardianGraceStatus(models.TextChoices):
    ACTIVE = "ACTIVE", "Vigente"
    RESOLVED = "RESOLVED", "Resuelta"
    EXPIRED = "EXPIRED", "Expirada"


class GuardianReplacementGrace(models.Model):
    """Única concesión histórica de gracia extraordinaria por menor durante MVP."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    family = models.ForeignKey(
        "families.Family", on_delete=models.PROTECT,
        related_name="guardian_replacement_graces",
    )
    child = models.OneToOneField(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT,
        related_name="guardian_replacement_grace",
    )
    revoked_relationship = models.ForeignKey(
        "families.GuardianRelationship", on_delete=models.PROTECT,
        related_name="replacement_graces_caused",
    )
    started_at = models.DateTimeField()
    expires_at = models.DateTimeField()
    status = models.CharField(
        max_length=10, choices=GuardianGraceStatus.choices,
        default=GuardianGraceStatus.ACTIVE,
    )
    resolved_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=models.Q(expires_at__gt=models.F("started_at")),
                name="families_grace_positive_duration",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(status=GuardianGraceStatus.ACTIVE, resolved_at__isnull=True)
                    | models.Q(
                        status__in=[GuardianGraceStatus.RESOLVED, GuardianGraceStatus.EXPIRED],
                        resolved_at__isnull=False,
                    )
                ),
                name="families_grace_status_resolution",
            ),
        ]

    def clean(self):
        from datetime import timedelta
        from django.core.exceptions import ValidationError

        super().clean()
        errors = {}
        if self.started_at is not None and self.expires_at is not None:
            if self.expires_at != self.started_at + timedelta(days=7):
                errors["expires_at"] = "La gracia debe durar exactamente siete días corridos."
        if self.revoked_relationship_id and self.child_id and self.family_id:
            relation = self.revoked_relationship
            if relation.child_id != self.child_id or relation.family_id != self.family_id:
                errors["revoked_relationship"] = "La tutela histórica no corresponde al menor y familia."
        if errors:
            raise ValidationError(errors)


class FamilyExtraordinaryRevocation(models.Model):
    """Operación durable: un UUID explícito por intervención extraordinaria."""

    id = models.UUIDField(primary_key=True, editable=False)
    family = models.ForeignKey(
        "families.Family", on_delete=models.PROTECT,
        related_name="extraordinary_revocations",
    )
    child = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT,
        related_name="extraordinary_revocations_as_child",
    )
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT,
        related_name="extraordinary_revocations_requested",
    )
    revoked_relationship = models.ForeignKey(
        "families.GuardianRelationship", on_delete=models.PROTECT,
        related_name="extraordinary_revocation_events",
    )
    promoted_relationship = models.ForeignKey(
        "families.GuardianRelationship", on_delete=models.PROTECT,
        null=True, blank=True,
        related_name="extraordinary_primary_promotions",
    )
    grace = models.ForeignKey(
        "families.GuardianReplacementGrace", on_delete=models.PROTECT,
        null=True, blank=True,
        related_name="extraordinary_revocations",
    )
    created_at = models.DateTimeField(auto_now_add=True)
