import re
from datetime import date

from django.core.exceptions import ValidationError
from django.utils import timezone


ALIAS_PATTERN = re.compile(r"[a-z0-9._]{3,30}")
PIN_PATTERN = re.compile(r"[0-9]{6}")

TRIVIAL_CHILD_PINS = {
    *(str(digit) * 6 for digit in range(10)),
    "012345",
    "123456",
    "543210",
    "654321",
}


def normalize_alias(value: str) -> str:
    """
    Normaliza un alias antes de validarlo o persistirlo.
    """
    if value is None:
        return ""

    return value.strip().lower()


def validate_alias(value: str) -> None:
    """
    Valida el formato de un alias ya normalizado.

    Reglas:
    - entre 3 y 30 caracteres;
    - solo letras minúsculas ASCII, números, punto y guion bajo;
    - no contiene el prefijo '@'.
    """
    if not value:
        raise ValidationError(
            "El alias es obligatorio.",
            code="alias_required",
        )

    if ALIAS_PATTERN.fullmatch(value) is None:
        raise ValidationError(
            (
                "El alias debe contener entre 3 y 30 caracteres "
                "y solo puede incluir letras minúsculas, números, "
                "puntos y guiones bajos."
            ),
            code="invalid_alias",
        )


def validate_birth_date(value: date) -> None:
    """
    Valida la fecha de nacimiento de un perfil infantil.
    """
    if value is None:
        raise ValidationError(
            "La fecha de nacimiento es obligatoria.",
            code="birth_date_required",
        )

    if value > timezone.localdate():
        raise ValidationError(
            "La fecha de nacimiento no puede estar en el futuro.",
            code="future_birth_date",
        )


def validate_child_pin(value: str) -> None:
    """
    Valida un PIN infantil antes de generar su hash.

    El PIN nunca debe persistirse ni registrarse en texto plano.
    """
    if not value:
        raise ValidationError(
            "El PIN es obligatorio.",
            code="pin_required",
        )

    if PIN_PATTERN.fullmatch(value) is None:
        raise ValidationError(
            "El PIN debe contener exactamente 6 dígitos.",
            code="invalid_pin_format",
        )

    if value in TRIVIAL_CHILD_PINS:
        raise ValidationError(
            "El PIN elegido es demasiado fácil de adivinar.",
            code="trivial_pin",
        )
