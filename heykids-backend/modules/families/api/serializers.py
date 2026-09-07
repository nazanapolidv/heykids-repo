from datetime import date, timedelta

from rest_framework import serializers

from django.core.exceptions import ValidationError as DjangoValidationError

from modules.accounts.models import User

from modules.families.exceptions import InvalidFamilyNameError
from modules.families.models import (
    Family,
    GuardianRelationship,
    GuardianInvitation,
)
from modules.families.services import (
    create_child_in_family,
    create_family,
    create_guardian_invitation,
    update_family,
)


class FamilySerializer(serializers.ModelSerializer):
    """
    Representación HTTP de una Family.

    No expone información innecesaria sobre otros usuarios ni
    detalles internos de autorización.
    """

    class Meta:
        model = Family
        fields = (
            "id",
            "name",
            "status",
            "created_at",
            "updated_at",
            "archived_at",
        )
        read_only_fields = fields


class FamilyCreateSerializer(serializers.Serializer):
    """
    Valida el payload de creación y delega la operación al servicio
    de dominio create_family().
    """

    name = serializers.CharField(
        min_length=1,
        max_length=100,
        allow_blank=False,
        trim_whitespace=True,
    )

    def create(self, validated_data):
        actor = self.context["actor"]

        try:
            return create_family(
                creator=actor,
                name=validated_data["name"],
            )

        except InvalidFamilyNameError as exc:
            raise serializers.ValidationError(
                {
                    "name": [
                        str(exc),
                    ],
                }
            ) from exc


class FamilyUpdateSerializer(serializers.Serializer):
    """
    Valida la modificación del nombre de una Family y delega
    la operación al servicio de dominio update_family().

    En M2 el único atributo editable mediante PATCH es name.
    """

    name = serializers.CharField(
        min_length=1,
        max_length=100,
        allow_blank=False,
        trim_whitespace=True,
        required=True,
    )

    def validate(self, attrs):
        if "name" not in attrs:
            raise serializers.ValidationError(
                {
                    "name": [
                        "Este campo es obligatorio.",
                    ],
                }
            )

        return attrs

    def update(self, instance, validated_data):
        actor = self.context["actor"]

        try:
            return update_family(
                family=instance,
                actor=actor,
                name=validated_data["name"],
            )

        except InvalidFamilyNameError as exc:
            raise serializers.ValidationError(
                {
                    "name": [
                        str(exc),
                    ],
                }
            ) from exc

class ChildSerializer(serializers.ModelSerializer):
    """
    Representación HTTP mínima de una identidad infantil.

    No expone credenciales, PIN, hash, intentos fallidos ni estado
    interno de autenticación.
    """

    birth_date = serializers.DateField(
        source="child_profile.birth_date",
        read_only=True,
    )

    class Meta:
        model = User
        fields = (
            "id",
            "alias",
            "user_type",
            "birth_date",
        )
        read_only_fields = fields


class ChildCreateSerializer(serializers.Serializer):
    """
    Valida el payload HTTP de creación de un CHILD dentro de una Family
    y delega la operación a create_child_in_family().
    """

    alias = serializers.CharField(
        min_length=3,
        max_length=30,
        trim_whitespace=True,
    )

    birth_date = serializers.DateField()

    pin = serializers.CharField(
        write_only=True,
        trim_whitespace=False,
    )

    def create(self, validated_data):
        family = self.context["family"]
        actor = self.context["actor"]

        try:
            return create_child_in_family(
                family=family,
                actor=actor,
                alias=validated_data["alias"],
                birth_date=validated_data["birth_date"],
                pin=validated_data["pin"],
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

class GuardianIdentitySerializer(serializers.ModelSerializer):
    """
    Representación mínima de un adulto cuando aparece como tutor.

    No expone email ni información de autenticación.
    """

    class Meta:
        model = User
        fields = (
            "id",
            "alias",
        )
        read_only_fields = fields


class GuardianRelationshipSerializer(serializers.ModelSerializer):
    """
    Representación pública de una tutela dentro de una Family.
    """

    guardian = GuardianIdentitySerializer(
        read_only=True,
    )

    class Meta:
        model = GuardianRelationship
        fields = (
            "id",
            "guardian",
            "role",
            "status",
            "created_at",
        )
        read_only_fields = fields


class TransferPrimarySerializer(serializers.Serializer):
    """
    Payload para seleccionar qué tutela SECONDARY debe convertirse
    en PRIMARY.
    """

    relationship_id = serializers.UUIDField()

class InvitationFamilySerializer(serializers.ModelSerializer):
    """
    Identidad mínima de una Family dentro de una invitación.
    """

    class Meta:
        model = Family
        fields = (
            "id",
            "name",
        )
        read_only_fields = fields


class InvitationChildSerializer(serializers.ModelSerializer):
    """
    Identidad mínima del menor asociado a una invitación.
    """

    class Meta:
        model = User
        fields = (
            "id",
            "alias",
        )
        read_only_fields = fields


class GuardianInvitationSerializer(serializers.ModelSerializer):
    """
    Representación pública de una invitación de tutor.

    No expone emails ni información de autenticación.
    """

    family = InvitationFamilySerializer(
        read_only=True,
    )

    child = InvitationChildSerializer(
        read_only=True,
    )

    invited_by = GuardianIdentitySerializer(
        read_only=True,
    )

    invitee = GuardianIdentitySerializer(
        read_only=True,
    )

    class Meta:
        model = GuardianInvitation
        fields = (
            "id",
            "family",
            "child",
            "invited_by",
            "invitee",
            "status",
            "created_at",
            "expires_at",
            "resolved_at",
        )
        read_only_fields = fields


class GuardianInvitationCreateSerializer(serializers.Serializer):
    """
    Recibe el email del adulto a invitar y delega la creación
    al servicio de dominio.

    El email solamente se utiliza para resolver al destinatario y
    nunca forma parte de la representación pública de la invitación.
    """

    invitee_email = serializers.EmailField(
        write_only=True,
    )

    def create(self, validated_data):
        return create_guardian_invitation(
            family=self.context["family"],
            child=self.context["child"],
            actor=self.context["actor"],
            invitee_email=validated_data[
                "invitee_email"
            ],
        )