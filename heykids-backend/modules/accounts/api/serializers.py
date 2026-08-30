from django.core.exceptions import ValidationError as DjangoValidationError

from rest_framework import serializers
from rest_framework_simplejwt.exceptions import InvalidToken, TokenError
from rest_framework_simplejwt.serializers import (
    TokenBlacklistSerializer,
    TokenRefreshSerializer,
)

from modules.accounts.models import User, UserType
from modules.accounts.services import (
    authenticate_adult,
    authenticate_child,
    change_child_pin,
    register_adult,
)
from modules.accounts.exceptions import (
    ChildCredentialLockedError,
    ChildPinUnchangedError,
    InvalidAdultCredentialsError,
    InvalidChildCredentialsError,
)

class ChildChangePinSerializer(serializers.Serializer):
    """
    Gestiona el cambio de PIN de un usuario infantil autenticado.

    La validación criptográfica y las reglas de seguridad
    permanecen en change_child_pin().
    """

    current_pin = serializers.CharField(
        write_only=True,
        trim_whitespace=False,
    )

    new_pin = serializers.CharField(
        write_only=True,
        trim_whitespace=False,
    )

    def create(self, validated_data):
        child = self.context["child"]

        try:
            change_child_pin(
                child=child,
                current_pin=validated_data["current_pin"],
                new_pin=validated_data["new_pin"],
            )

        except InvalidChildCredentialsError as exc:
            raise serializers.ValidationError(
                {
                    "current_pin": [
                        "PIN actual inválido."
                    ]
                }
            ) from exc

        except ChildCredentialLockedError as exc:
            raise serializers.ValidationError(
                {
                    "non_field_errors": [
                        "Credencial temporalmente bloqueada."
                    ]
                }
            ) from exc

        except ChildPinUnchangedError as exc:
            raise serializers.ValidationError(
                {
                    "new_pin": [
                        "El nuevo PIN debe ser distinto del actual."
                    ]
                }
            ) from exc

        except DjangoValidationError as exc:
            if hasattr(exc, "message_dict"):
                raise serializers.ValidationError(
                    exc.message_dict
                ) from exc

            raise serializers.ValidationError(
                {
                    "new_pin": exc.messages,
                }
            ) from exc

        return child

class AdultRegisterSerializer(serializers.Serializer):
    """
    Valida el payload HTTP de registro adulto y delega
    la creación de la cuenta a register_adult().
    """

    id = serializers.UUIDField(
        read_only=True,
    )

    email = serializers.EmailField()

    alias = serializers.CharField(
        min_length=3,
        max_length=30,
    )

    password = serializers.CharField(
        write_only=True,
        trim_whitespace=False,
    )

    user_type = serializers.ChoiceField(
        choices=UserType.choices,
        read_only=True,
    )

    def create(self, validated_data):
        try:
            return register_adult(
                email=validated_data["email"],
                alias=validated_data["alias"],
                password=validated_data["password"],
            )

        except DjangoValidationError as exc:
            if hasattr(exc, "message_dict"):
                raise serializers.ValidationError(
                    exc.message_dict
                ) from exc

            raise serializers.ValidationError(
                {
                    "non_field_errors": exc.messages,
                }
            ) from exc

class AdultLoginSerializer(serializers.Serializer):
    """
    Valida credenciales de login adulto y delega la
    autenticación al servicio de dominio.
    """

    email = serializers.EmailField(
        write_only=True,
    )

    password = serializers.CharField(
        write_only=True,
        trim_whitespace=False,
    )

    def validate(self, attrs):
        try:
            user = authenticate_adult(
                email=attrs["email"],
                password=attrs["password"],
            )

        except InvalidAdultCredentialsError as exc:
            raise serializers.ValidationError(
                {
                    "non_field_errors": [
                        "Credenciales inválidas."
                    ]
                }
            ) from exc

        attrs["user"] = user

        return attrs

class SessionUserSerializer(serializers.ModelSerializer):
    """
    Representación mínima del usuario autenticado expuesta al cliente.
    """

    class Meta:
        model = User
        fields = (
            "id",
            "alias",
            "user_type",
        )
        read_only_fields = fields

class SessionRefreshSerializer(serializers.Serializer):
    """
    Valida y rota un Refresh Token.

    La forma en que el refresh llega al backend o vuelve al cliente
    depende del transporte Web/Mobile y se resuelve en las views.
    """

    refresh = serializers.CharField(
        write_only=True,
    )

    def validate(self, attrs):
        token_serializer = TokenRefreshSerializer(
            data={
                "refresh": attrs["refresh"],
            }
        )

        try:
            token_serializer.is_valid(
                raise_exception=True
            )
        except TokenError as exc:
            raise InvalidToken(
                "Sesión inválida o expirada."
            ) from exc

        attrs["access_token"] = (
            token_serializer.validated_data["access"]
        )

        attrs["refresh_token"] = (
            token_serializer.validated_data["refresh"]
        )

        return attrs

class SessionLogoutSerializer(serializers.Serializer):
    """
    Invalida un Refresh Token agregándolo a la blacklist.

    El transporte del token depende del cliente:
    Web utiliza cookie HttpOnly y Mobile utiliza JSON.
    """

    refresh = serializers.CharField(
        write_only=True,
    )

    def validate(self, attrs):
        token_serializer = TokenBlacklistSerializer(
            data={
                "refresh": attrs["refresh"],
            }
        )

        try:
            token_serializer.is_valid(
                raise_exception=True
            )
        except TokenError as exc:
            raise InvalidToken(
                "Sesión inválida o expirada."
            ) from exc

        return attrs

class ChildLoginSerializer(serializers.Serializer):
    """
    Valida las credenciales de login infantil y delega
    la autenticación al servicio authenticate_child().
    """

    alias = serializers.CharField(
        write_only=True,
        min_length=3,
        max_length=30,
    )

    pin = serializers.CharField(
        write_only=True,
        trim_whitespace=False,
    )

    def validate(self, attrs):
        try:
            user = authenticate_child(
                alias=attrs["alias"],
                pin=attrs["pin"],
            )

        except InvalidChildCredentialsError as exc:
            raise serializers.ValidationError(
                {
                    "non_field_errors": [
                        "Credenciales inválidas."
                    ]
                }
            ) from exc

        except ChildCredentialLockedError as exc:
            raise serializers.ValidationError(
                {
                    "non_field_errors": [
                        "Credencial temporalmente bloqueada."
                    ]
                }
            ) from exc

        attrs["user"] = user

        return attrs