from collections.abc import Mapping

from rest_framework import serializers

from modules.contacts.models import (
    ContactBlockReason,
    ContactRequestStatus,
)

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

class ContactRequestCreationOutputSerializer(serializers.Serializer):
    """
    Respuesta mínima de una solicitud creada.

    El ID identifica la solicitud propia y permite cancelarla
    posteriormente. No se exponen IDs de niños, familias,
    pares, aprobaciones ni tokens de discovery.
    """

    id = serializers.UUIDField(read_only=True)
    target_alias = serializers.CharField(
        source="target.alias",
        read_only=True,
    )
    status = serializers.CharField(read_only=True)
    created_at = serializers.DateTimeField(read_only=True)

class ContactRequestHistoryOutputSerializer(serializers.Serializer):
    """
    Representación de una solicitud dentro del alcance propio.

    La dirección se recibe desde la view, nunca desde el cliente.
    No expone identidades internas ni decisiones parentales.
    """

    id = serializers.UUIDField(read_only=True)
    other_alias = serializers.SerializerMethodField()
    direction = serializers.SerializerMethodField()
    status = serializers.CharField(read_only=True)
    created_at = serializers.DateTimeField(read_only=True)
    updated_at = serializers.DateTimeField(read_only=True)
    resolved_at = serializers.DateTimeField(read_only=True)

    def get_other_alias(self, obj):
        if self.context["direction"] == "SENT":
            return obj.target.alias
        return obj.requester.alias

    def get_direction(self, obj):
        return self.context["direction"]

class ContactApprovalOutputSerializer(serializers.Serializer):
    """
    Representación mínima de una aprobación dentro
    del alcance parental.

    No expone IDs de CHILD, familias, pares ni datos
    de responsables de la otra familia.
    """

    id = serializers.UUIDField(read_only=True)
    request_id = serializers.UUIDField(
        source="contact_request_id",
        read_only=True,
    )
    child_alias = serializers.CharField(
        source="child.alias",
        read_only=True,
    )
    other_alias = serializers.SerializerMethodField()
    direction = serializers.SerializerMethodField()
    decision = serializers.CharField(read_only=True)
    request_status = serializers.CharField(
        source="contact_request.status",
        read_only=True,
    )
    created_at = serializers.DateTimeField(read_only=True)
    decided_at = serializers.DateTimeField(read_only=True)

    def get_other_alias(self, obj):
        contact_request = obj.contact_request

        if obj.child_id == contact_request.requester_id:
            return contact_request.target.alias

        return contact_request.requester.alias

    def get_direction(self, obj):
        if obj.child_id == obj.contact_request.requester_id:
            return "SENT"

        return "RECEIVED"

class ContactRelationshipOutputSerializer(serializers.Serializer):
    """
    Relación activa visible para el CHILD autenticado.

    No revela qué lado originó un eventual bloqueo.
    """

    id = serializers.UUIDField(read_only=True)
    alias = serializers.SerializerMethodField()
    status = serializers.CharField(read_only=True)
    communication_enabled = serializers.SerializerMethodField()
    created_at = serializers.DateTimeField(read_only=True)

    def get_alias(self, obj):
        child = self.context["child"]

        if obj.pair.child_a_id == child.pk:
            return obj.pair.child_b.alias

        return obj.pair.child_a.alias

    def get_communication_enabled(self, obj):
        """Estado informativo según autorización efectiva M4.5.

        No concede permisos de envío. Messaging revalida la
        autorización al resolver conversaciones y enviar mensajes.
        """
        from modules.messaging.authorization import (
            current_communication_authorization,
        )

        child = self.context["child"]

        if obj.pair.child_a_id == child.pk:
            other = obj.pair.child_b
        else:
            other = obj.pair.child_a

        authorization = current_communication_authorization(
            child_id=child.pk,
            counterpart_id=other.pk,
        )

        return (
            authorization is not None
            and authorization.conversation_type == "CHILD_CHILD"
            and authorization.authorization_type == "CONTACT_RELATIONSHIP"
        )


class ContactBlockOutputSerializer(serializers.Serializer):
    """
    Bloqueo creado por el CHILD autenticado.
    """

    id = serializers.UUIDField(read_only=True)
    relationship_id = serializers.UUIDField(
        source="origin_relationship_id",
        read_only=True,
    )
    blocked_alias = serializers.CharField(
        source="blocked.alias",
        read_only=True,
    )
    reason = serializers.CharField(read_only=True)
    status = serializers.CharField(read_only=True)
    created_at = serializers.DateTimeField(read_only=True)

class GuardianContactRequestOutputSerializer(serializers.Serializer):
    """
    Historial de solicitudes visible por el responsable.
    """

    id = serializers.UUIDField(read_only=True)
    other_alias = serializers.SerializerMethodField()
    direction = serializers.SerializerMethodField()
    status = serializers.CharField(read_only=True)
    created_at = serializers.DateTimeField(read_only=True)
    updated_at = serializers.DateTimeField(read_only=True)
    resolved_at = serializers.DateTimeField(read_only=True)

    def get_other_alias(self, obj):
        child = self.context["child"]

        if obj.requester_id == child.pk:
            return obj.target.alias

        return obj.requester.alias

    def get_direction(self, obj):
        child = self.context["child"]

        if obj.requester_id == child.pk:
            return "SENT"

        return "RECEIVED"


class GuardianContactRelationshipOutputSerializer(
    serializers.Serializer
):
    """
    Historial de relaciones del CHILD supervisado.

    Incluye relaciones ACTIVE y REVOKED.
    """

    id = serializers.UUIDField(read_only=True)
    other_alias = serializers.SerializerMethodField()
    status = serializers.CharField(read_only=True)
    created_at = serializers.DateTimeField(read_only=True)
    updated_at = serializers.DateTimeField(read_only=True)
    revoked_at = serializers.DateTimeField(read_only=True)

    def get_other_alias(self, obj):
        child = self.context["child"]

        if obj.pair.child_a_id == child.pk:
            return obj.pair.child_b.alias

        return obj.pair.child_a.alias


class GuardianContactBlockOutputSerializer(serializers.Serializer):
    """
    Historial de bloqueos iniciados por el CHILD supervisado.

    El selector garantiza que no se expongan motivos de
    bloqueos iniciados por la otra familia.
    """

    id = serializers.UUIDField(read_only=True)
    relationship_id = serializers.UUIDField(
        source="origin_relationship_id",
        read_only=True,
    )
    blocked_alias = serializers.CharField(
        source="blocked.alias",
        read_only=True,
    )
    reason = serializers.CharField(read_only=True)
    status = serializers.CharField(read_only=True)
    created_at = serializers.DateTimeField(read_only=True)
    updated_at = serializers.DateTimeField(read_only=True)
    resolved_at = serializers.DateTimeField(read_only=True)

class ContactBlockManagementOutputSerializer(serializers.Serializer):
    """
    Resultado mínimo de resolver un bloqueo.
    """

    id = serializers.UUIDField(read_only=True)
    status = serializers.CharField(read_only=True)
    resolved_at = serializers.DateTimeField(read_only=True)


class ContactRelationshipManagementOutputSerializer(
    serializers.Serializer
):
    """
    Resultado mínimo de revocar una relación.
    """

    id = serializers.UUIDField(read_only=True)
    status = serializers.CharField(read_only=True)
    revoked_at = serializers.DateTimeField(read_only=True)