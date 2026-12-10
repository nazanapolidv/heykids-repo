from datetime import date, timedelta

from django.db import transaction
from django.utils import timezone
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from django.contrib.auth import authenticate
from django.contrib.auth.hashers import check_password, make_password

from .exceptions import (
    ChildCredentialLockedError,
    ChildPinUnchangedError,
    InvalidAdultCredentialsError,
    InvalidChildCredentialsError,
)
from .models import ChildCredential, ChildProfile, User, UserType
from .validators import normalize_alias, validate_child_pin

_DUMMY_CHILD_PIN_HASH = make_password("000000")

def register_adult(
    *,
    email: str,
    alias: str,
    password: str,
) -> User:
    """
    Registra una cuenta adulta.

    La creación y validación de la política de contraseña se realizan
    dentro de una única transacción para evitar cuentas parciales.
    """

    with transaction.atomic():
        adult = User.objects.create_adult(
            email=email,
            alias=alias,
            password=password,
        )

        try:
            validate_password(
                password,
                user=adult,
            )
        except DjangoValidationError as exc:
            # Conservamos el detalle de los validadores y asociamos
            # exclusivamente sus errores al campo password.
            raise DjangoValidationError(
                {"password": exc.error_list}
            ) from exc

    return adult

def authenticate_adult(
    *,
    email: str,
    password: str,
) -> User:
    """
    Autentica una cuenta adulta mediante email + password.

    Utiliza el backend de autenticación de Django para centralizar
    la verificación segura de contraseñas y el estado de la cuenta.
    """

    normalized_email = email.strip().lower() if email else ""

    if not normalized_email or not password:
        raise InvalidAdultCredentialsError()

    user = authenticate(
        email=normalized_email,
        password=password,
    )

    if (
        user is None
        or user.user_type != UserType.ADULT
        or not user.is_active
    ):
        raise InvalidAdultCredentialsError()

    return user

def register_child(
    *,
    alias: str,
    birth_date: date,
    pin: str,
) -> User:
    """
    Registra una identidad infantil completa.

    Crea User, ChildProfile y ChildCredential dentro de una única
    transacción para evitar estados infantiles parciales.
    """

    with transaction.atomic():
        child = User.objects.create_child(
            alias=alias,
        )

        profile = ChildProfile(
            user=child,
            birth_date=birth_date,
        )
        profile.full_clean()
        profile.save(force_insert=True)

        credential = ChildCredential(
            user=child,
        )
        credential.set_pin(pin)
        credential.full_clean()
        credential.save(force_insert=True)

    return child

def change_child_pin(
    *,
    child: User,
    current_pin: str,
    new_pin: str,
) -> None:
    """
    Cambia el PIN de una cuenta infantil.

    Requiere conocer el PIN actual y respeta la misma política
    de intentos fallidos y bloqueo utilizada durante la autenticación.
    """

    # Rechazamos el nuevo PIN antes de iniciar operaciones de escritura.
    validate_child_pin(new_pin)

    outcome = "invalid"
    locked_until = None

    with transaction.atomic():
        try:
            credential = (
                ChildCredential.objects
                .select_for_update()
                .select_related("user")
                .get(
                    user=child,
                    user__user_type=UserType.CHILD,
                    user__is_active=True,
                )
            )
        except ChildCredential.DoesNotExist:
            credential = None

        if credential is not None:
            now = timezone.now()

            if (
                credential.locked_until is not None
                and credential.locked_until > now
            ):
                outcome = "locked"
                locked_until = credential.locked_until

            else:
                # Limpia un bloqueo que ya expiró.
                if credential.locked_until is not None:
                    credential.failed_attempts = 0
                    credential.locked_until = None

                if not credential.check_pin(current_pin):
                    credential.failed_attempts += 1

                    if (
                        credential.failed_attempts
                        >= ChildCredential.MAX_FAILED_ATTEMPTS
                    ):
                        credential.failed_attempts = (
                            ChildCredential.MAX_FAILED_ATTEMPTS
                        )
                        credential.locked_until = (
                            now
                            + timedelta(
                                minutes=ChildCredential.LOCK_MINUTES
                            )
                        )

                        outcome = "locked"
                        locked_until = credential.locked_until

                    else:
                        outcome = "invalid"

                    credential.save(
                        update_fields=[
                            "failed_attempts",
                            "locked_until",
                            "updated_at",
                        ]
                    )

                elif credential.check_pin(new_pin):
                    # El PIN actual era correcto, pero el nuevo es igual.
                    credential.failed_attempts = 0
                    credential.locked_until = None

                    credential.save(
                        update_fields=[
                            "failed_attempts",
                            "locked_until",
                            "updated_at",
                        ]
                    )

                    outcome = "unchanged"

                else:
                    credential.set_pin(new_pin)
                    credential.failed_attempts = 0
                    credential.locked_until = None

                    credential.save(
                        update_fields=[
                            "pin_hash",
                            "pin_changed_at",
                            "failed_attempts",
                            "locked_until",
                            "updated_at",
                        ]
                    )

                    outcome = "success"

    if outcome == "success":
        return

    if outcome == "locked":
        raise ChildCredentialLockedError(locked_until)

    if outcome == "unchanged":
        raise ChildPinUnchangedError()

    raise InvalidChildCredentialsError()

def authenticate_child(
    *,
    alias: str,
    pin: str,
) -> User:
    """
    Autentica una cuenta infantil mediante alias + PIN.

    La credencial se bloquea temporalmente después de cinco intentos
    consecutivos fallidos.

    Se utiliza SELECT ... FOR UPDATE para serializar modificaciones
    concurrentes sobre el contador de intentos.
    """

    normalized_alias = normalize_alias(alias)

    if not normalized_alias:
        raise InvalidChildCredentialsError()

    outcome = "invalid"
    authenticated_user = None
    locked_until = None

    with transaction.atomic():
        try:
            credential = (
                ChildCredential.objects
                .select_for_update()
                .select_related("user")
                .get(
                    user__alias=normalized_alias,
                    user__user_type=UserType.CHILD,
                    user__is_active=True,
                )
            )
        except ChildCredential.DoesNotExist:
            credential = None

        if credential is None:
            check_password(
                pin,
                _DUMMY_CHILD_PIN_HASH,
            )

        if credential is not None:
            now = timezone.now()

            # La cuenta continúa dentro del período de bloqueo.
            if (
                credential.locked_until is not None
                and credential.locked_until > now
            ):
                outcome = "locked"
                locked_until = credential.locked_until

            else:
                # Si existía un bloqueo ya vencido, comienza una nueva
                # ventana de intentos.
                if credential.locked_until is not None:
                    credential.failed_attempts = 0
                    credential.locked_until = None

                if credential.check_pin(pin):
                    credential.failed_attempts = 0
                    credential.locked_until = None

                    credential.save(
                        update_fields=[
                            "failed_attempts",
                            "locked_until",
                            "updated_at",
                        ]
                    )

                    authenticated_user = credential.user
                    outcome = "success"

                else:
                    credential.failed_attempts += 1

                    if (
                        credential.failed_attempts
                        >= ChildCredential.MAX_FAILED_ATTEMPTS
                    ):
                        credential.failed_attempts = (
                            ChildCredential.MAX_FAILED_ATTEMPTS
                        )

                        credential.locked_until = (
                            now
                            + timedelta(
                                minutes=ChildCredential.LOCK_MINUTES
                            )
                        )

                        outcome = "locked"
                        locked_until = credential.locked_until

                    else:
                        outcome = "invalid"

                    credential.save(
                        update_fields=[
                            "failed_attempts",
                            "locked_until",
                            "updated_at",
                        ]
                    )

    # Las excepciones se lanzan DESPUÉS de salir del atomic().
    # Así, los intentos fallidos quedan persistidos antes de informar
    # el resultado al caller.

    if outcome == "success":
        return authenticated_user

    if outcome == "locked":
        raise ChildCredentialLockedError(locked_until)

    raise InvalidChildCredentialsError()
