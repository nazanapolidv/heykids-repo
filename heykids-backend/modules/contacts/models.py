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
