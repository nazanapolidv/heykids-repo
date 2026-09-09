from collections.abc import Mapping

from rest_framework import serializers

from modules.contacts.models import ContactBlockReason


class StrictInputSerializer(serializers.Serializer):
    """
    Rechaza campos que no pertenecen al contrato HTTP.

    DRF normalmente ignora campos desconocidos. En Contacts
    preferimos rechazarlos para evitar que el cliente crea
    que puede controlar identidad, autorización o estados.
    """

    def to_internal_value(self, data):
        if isinstance(data, Mapping):
            unknown = set(data) - set(self.fields)

            if unknown:
                raise serializers.ValidationError({
                    "non_field_errors": [
                        "El payload contiene campos no permitidos."
                    ]
                })

        return super().to_internal_value(data)


class AliasDiscoveryInputSerializer(StrictInputSerializer):
    alias = serializers.CharField(
        min_length=1,
        max_length=30,
        allow_blank=False,
        trim_whitespace=True,
    )

    def validate_alias(self, value):
        # Misma normalización exacta utilizada por Contacts.
        # No realiza búsquedas parciales ni aproximadas.
        return value.lower()


class QRTokenInputSerializer(StrictInputSerializer):
    raw_token = serializers.CharField(
        min_length=1,
        max_length=128,
        allow_blank=False,
        trim_whitespace=True,
        write_only=True,
    )


class ContactRequestByAliasInputSerializer(
    AliasDiscoveryInputSerializer
):
    pass


class ContactRequestByQRInputSerializer(QRTokenInputSerializer):
    pass


class ContactBlockInputSerializer(StrictInputSerializer):
    reason = serializers.ChoiceField(
        choices=ContactBlockReason.choices,
        default=ContactBlockReason.NOT_SPECIFIED,
    )


class EmptyInputSerializer(StrictInputSerializer):
    """
    Para acciones que no reciben parámetros de negocio.

    El actor y el recurso se obtienen del JWT y de la URL.
    """

    pass

class ContactDiscoveryOutputSerializer(serializers.Serializer):
    """
    Representación mínima de un CHILD disponible para discovery.
    """

    alias = serializers.CharField(read_only=True)