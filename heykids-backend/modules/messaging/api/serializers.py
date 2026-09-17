from collections.abc import Mapping

from rest_framework import serializers

from modules.messaging.pagination import (
    DEFAULT_MESSAGE_PAGE_LIMIT,
    MAX_MESSAGE_PAGE_LIMIT,
)
from modules.messaging.validation import (
    MessageInputValidationError,
    normalize_message_body,
)


class StrictInputSerializer(serializers.Serializer):
    """
    Rechaza campos ajenos al contrato HTTP de Messaging.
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


class ResolveConversationInputSerializer(
    StrictInputSerializer
):
    relationship_id = serializers.UUIDField()


class SendMessageInputSerializer(
    StrictInputSerializer
):
    client_message_id = serializers.UUIDField()

    body = serializers.CharField(
        allow_blank=True,
        trim_whitespace=False,
    )

    def validate_body(self, value):
        try:
            return normalize_message_body(value)
        except MessageInputValidationError as exc:
            raise serializers.ValidationError(
                str(exc)
            ) from exc


class MessageHistoryQuerySerializer(
    StrictInputSerializer
):
    before = serializers.CharField(
        required=False,
        allow_blank=False,
    )
    after = serializers.CharField(
        required=False,
        allow_blank=False,
    )
    limit = serializers.IntegerField(
        required=False,
        min_value=1,
        max_value=MAX_MESSAGE_PAGE_LIMIT,
        default=DEFAULT_MESSAGE_PAGE_LIMIT,
    )

    def validate(self, attrs):
        if (
            "before" in attrs
            and "after" in attrs
        ):
            raise serializers.ValidationError(
                "before y after son mutuamente excluyentes."
            )

        return attrs


class EmptyQuerySerializer(
    StrictInputSerializer
):
    pass


class ConversationOutputSerializer(
    serializers.Serializer
):
    id = serializers.UUIDField(
        read_only=True
    )
    counterpart_alias = serializers.CharField(
        read_only=True
    )
    communication_enabled = serializers.BooleanField(
        read_only=True
    )
    created_at = serializers.DateTimeField(
        read_only=True
    )
    last_message_at = serializers.DateTimeField(
        read_only=True,
        allow_null=True,
    )


class MessageOutputSerializer(
    serializers.Serializer
):
    id = serializers.UUIDField(
        source="message.id",
        read_only=True,
    )
    conversation_id = serializers.UUIDField(
        source="message.conversation_id",
        read_only=True,
    )
    sequence = serializers.IntegerField(
        source="message.sequence",
        read_only=True,
    )
    body = serializers.CharField(
        source="message.body",
        read_only=True,
    )
    sent_by_me = serializers.BooleanField(
        source="message.sent_by_me",
        read_only=True,
    )
    client_message_id = serializers.UUIDField(
        source="message.client_message_id",
        read_only=True,
        allow_null=True,
    )
    created_at = serializers.DateTimeField(
        source="message.created_at",
        read_only=True,
    )
    cursor = serializers.CharField(
        read_only=True,
    )


class ConversationListQuerySerializer(
    StrictInputSerializer
):
    cursor = serializers.CharField(
        required=False,
        allow_blank=False,
    )


class WSTicketIssueInputSerializer(
    StrictInputSerializer
):
    """
    POST sin payload funcional.
    Rechaza cualquier campo desconocido.
    """

    pass


class WSTicketOutputSerializer(
    serializers.Serializer
):
    ticket = serializers.CharField(
        read_only=True,
    )
    expires_in = serializers.IntegerField(
        read_only=True,
        min_value=1,
        max_value=60,
    )
