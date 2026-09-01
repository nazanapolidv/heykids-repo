import uuid

from django.conf import settings
from django.contrib.auth.hashers import check_password, make_password
from django.contrib.auth.models import AbstractBaseUser, PermissionsMixin
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator
from django.db import models
from django.db.models import Q
from django.db.models.functions import Lower
from django.utils import timezone

from .managers import UserManager
from .validators import (
    normalize_alias,
    validate_alias,
    validate_birth_date,
    validate_child_pin,
)


class UserType(models.TextChoices):
    ADULT = "ADULT", "Adulto"
    CHILD = "CHILD", "Niño"


class User(AbstractBaseUser, PermissionsMixin):
    """
    Identidad principal de HeyKids.

    Los adultos se autentican mediante email + password.
    Los niños utilizan ChildCredential y no poseen password estándar usable.
    """

    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False,
    )

    user_type = models.CharField(
        max_length=10,
        choices=UserType.choices,
    )

    email = models.EmailField(
        max_length=254,
        null=True,
        blank=True,
        unique=True,
    )

    alias = models.CharField(
        max_length=30,
    )

    is_active = models.BooleanField(
        default=True,
    )

    is_staff = models.BooleanField(
        default=False,
    )

    date_joined = models.DateTimeField(
        default=timezone.now,
        editable=False,
    )

    updated_at = models.DateTimeField(
        auto_now=True,
    )

    objects = UserManager()

    USERNAME_FIELD = "email"
    EMAIL_FIELD = "email"
    REQUIRED_FIELDS = ["alias"]

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=(
                    (
                        Q(
                            user_type=UserType.ADULT,
                            email__isnull=False,
                        )
                        & ~Q(email="")
                    )
                    | Q(
                        user_type=UserType.CHILD,
                        email__isnull=True,
                    )
                ),
                name="accounts_user_email_matches_type",
            ),
            models.UniqueConstraint(
                Lower("email"),
                condition=Q(email__isnull=False),
                name="accounts_user_email_ci_unique",
            ),
            models.UniqueConstraint(
                Lower("alias"),
                name="accounts_user_alias_ci_unique",
            ),
        ]

    def clean(self):
        super().clean()

        self.alias = normalize_alias(self.alias)
        validate_alias(self.alias)

        if self.user_type == UserType.ADULT:
            if not self.email:
                raise ValidationError(
                    {
                        "email": (
                            "Las cuentas adultas requieren una dirección "
                            "de correo electrónico."
                        )
                    }
                )

            self.email = self.email.strip().lower()

        elif self.user_type == UserType.CHILD:
            if self.email:
                raise ValidationError(
                    {
                        "email": (
                            "Las cuentas infantiles no pueden tener "
                            "correo electrónico."
                        )
                    }
                )

            self.email = None

            if self.has_usable_password():
                raise ValidationError(
                    {
                        "password": (
                            "Las cuentas infantiles no pueden utilizar "
                            "el mecanismo estándar de contraseña."
                        )
                    }
                )

    def __str__(self):
        return f"@{self.alias}"


class ChildProfile(models.Model):
    """
    Información específica de una identidad infantil.
    """

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="child_profile",
        primary_key=True,
    )

    birth_date = models.DateField(
        validators=[validate_birth_date],
    )

    created_at = models.DateTimeField(
        auto_now_add=True,
    )

    updated_at = models.DateTimeField(
        auto_now=True,
    )

    def clean(self):
        super().clean()

        if self.user.user_type != UserType.CHILD:
            raise ValidationError(
                {
                    "user": (
                        "ChildProfile solo puede pertenecer "
                        "a una cuenta infantil."
                    )
                }
            )

    def __str__(self):
        return f"Perfil infantil de @{self.user.alias}"


class ChildCredential(models.Model):
    """
    Credencial de autenticación infantil.

    Nunca almacena el PIN en texto plano.
    """

    MAX_FAILED_ATTEMPTS = 5
    LOCK_MINUTES = 15

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="child_credential",
        primary_key=True,
    )

    pin_hash = models.CharField(
        max_length=128,
        editable=False,
    )

    failed_attempts = models.PositiveSmallIntegerField(
        default=0,
        validators=[
            MaxValueValidator(MAX_FAILED_ATTEMPTS),
        ],
    )

    locked_until = models.DateTimeField(
        null=True,
        blank=True,
    )

    pin_changed_at = models.DateTimeField(
        default=timezone.now,
        editable=False,
    )

    created_at = models.DateTimeField(
        auto_now_add=True,
    )

    updated_at = models.DateTimeField(
        auto_now=True,
    )

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=Q(failed_attempts__lte=5),
                name="accounts_childcredential_attempts_lte_5",
            ),
        ]

    def clean(self):
        super().clean()

        if self.user.user_type != UserType.CHILD:
            raise ValidationError(
                {
                    "user": (
                        "ChildCredential solo puede pertenecer "
                        "a una cuenta infantil."
                    )
                }
            )

    def set_pin(self, raw_pin: str) -> None:
        """
        Valida y almacena exclusivamente el hash del nuevo PIN.
        """
        validate_child_pin(raw_pin)

        self.pin_hash = make_password(raw_pin)
        self.pin_changed_at = timezone.now()

    def check_pin(self, raw_pin: str) -> bool:
        """
        Compara un PIN candidato contra el hash persistido.
        """
        if not self.pin_hash:
            return False

        return check_password(raw_pin, self.pin_hash)

    @property
    def is_locked(self) -> bool:
        """
        Indica si la credencial se encuentra actualmente bloqueada.
        """
        return (
            self.locked_until is not None
            and self.locked_until > timezone.now()
        )

    def __str__(self):
        return f"Credencial infantil de @{self.user.alias}"
