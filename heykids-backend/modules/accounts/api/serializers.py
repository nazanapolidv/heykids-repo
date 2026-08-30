from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import serializers

from modules.accounts.models import User, UserType
from modules.accounts.services import (
    authenticate_adult,
    register_adult,
)
from modules.accounts.exceptions import InvalidAdultCredentialsError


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