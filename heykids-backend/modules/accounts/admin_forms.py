from django import forms
from django.contrib.auth.forms import ReadOnlyPasswordHashField
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError

from .models import User, UserType
from .validators import normalize_alias, validate_alias


class AdminAdultCreationForm(forms.ModelForm):
    """
    Formulario de Django Admin para crear cuentas adultas.

    Los niños deben registrarse mediante register_child(), ya que
    necesitan User + ChildProfile + ChildCredential atómicamente.
    """

    password1 = forms.CharField(
        label="Contraseña",
        widget=forms.PasswordInput,
        strip=False,
    )

    password2 = forms.CharField(
        label="Confirmar contraseña",
        widget=forms.PasswordInput,
        strip=False,
    )

    class Meta:
        model = User
        fields = ("email", "alias")

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()

        if User.objects.filter(email__iexact=email).exists():
            raise ValidationError(
                "Ya existe una cuenta con este correo electrónico."
            )

        return email

    def clean_alias(self):
        alias = normalize_alias(self.cleaned_data["alias"])
        validate_alias(alias)

        if User.objects.filter(alias__iexact=alias).exists():
            raise ValidationError(
                "Ya existe una cuenta con este alias."
            )

        return alias

    def clean(self):
        cleaned_data = super().clean()

        password1 = cleaned_data.get("password1")
        password2 = cleaned_data.get("password2")

        if password1 and password2:
            if password1 != password2:
                self.add_error(
                    "password2",
                    "Las contraseñas no coinciden.",
                )
            else:
                validate_password(
                    password2,
                    self.instance,
                )

        return cleaned_data

    def save(self, commit=True):
        user = super().save(commit=False)

        user.user_type = UserType.ADULT
        user.set_password(self.cleaned_data["password1"])

        if commit:
            user.full_clean()
            user.save()

        return user


class AdminUserChangeForm(forms.ModelForm):
    """
    Formulario para modificar usuarios existentes sin exponer
    ni permitir editar directamente el hash de contraseña.
    """

    password = ReadOnlyPasswordHashField(
        label="Contraseña",
    )

    class Meta:
        model = User
        fields = "__all__"

    def clean_password(self):
        return self.initial["password"]
