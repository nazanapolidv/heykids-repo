"""Contratos HTTP de M7.3."""

from rest_framework import serializers


class AlertSummarySerializer(serializers.Serializer):
    alert_id = serializers.UUIDField(read_only=True)
    subject_child_id = serializers.UUIDField(read_only=True)
    conversation_id = serializers.UUIDField(read_only=True)
    event_at = serializers.DateTimeField(read_only=True)
    granted_at = serializers.DateTimeField(read_only=True)
    read_at = serializers.DateTimeField(read_only=True, allow_null=True)


class AlertListQuerySerializer(serializers.Serializer):
    subject_child_id = serializers.UUIDField(required=False)

    limit = serializers.IntegerField(
        required=False,
        default=20,
        min_value=1,
        max_value=50,
    )
    offset = serializers.IntegerField(
        required=False,
        default=0,
        min_value=0,
        max_value=10000,
    )
