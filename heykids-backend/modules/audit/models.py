import uuid

from django.conf import settings
from django.db import models


class AuditEvent(models.Model):
    """
    Evento historico de auditoria.

    Registra una intervencion administrativa
    sin almacenar contenido de conversaciones,
    credenciales ni material criptografico.
    """

    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False,
    )

    operation_id = models.UUIDField(
        db_index=True,
    )

    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="audit_events_performed",
    )

    event_type = models.CharField(
        max_length=64,
    )

    child = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="audit_events_as_child",
        null=True,
        blank=True,
    )

    adult = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="audit_events_as_adult",
        null=True,
        blank=True,
    )

    resource_type = models.CharField(
        max_length=64,
    )

    resource_id = models.UUIDField()

    metadata = models.JSONField(
        default=dict,
        blank=True,
    )

    created_at = models.DateTimeField(
        auto_now_add=True,
    )

    class Meta:
        ordering = ["-created_at"]

        indexes = [
            models.Index(
                fields=["event_type", "created_at"],
                name="audit_event_type_created_idx",
            ),
            models.Index(
                fields=["resource_type", "resource_id"],
                name="audit_event_resource_idx",
            ),
        ]

    def __str__(self):
        return (
            f"{self.event_type} "
            f"({self.operation_id})"
        )
