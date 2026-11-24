"""Validadores de contraseña para cuentas de HeyKids."""

from django.core.exceptions import ValidationError


class UppercaseAndDigitPasswordValidator:
    """Exige una mayúscula ASCII y un dígito decimal ASCII."""

    def validate(self, password, user=None):
        errors = []

        if not any("A" <= char <= "Z" for char in password):
            errors.append(
                ValidationError(
                    "La contraseña debe contener al menos una letra mayúscula.",
                    code="password_no_uppercase",
                )
            )

        if not any("0" <= char <= "9" for char in password):
            errors.append(
                ValidationError(
                    "La contraseña debe contener al menos un número.",
                    code="password_no_digit",
                )
            )

        if errors:
            raise ValidationError(errors)

    def get_help_text(self):
        return (
            "La contraseña debe contener al menos una "
            "letra mayúscula y un número."
        )
