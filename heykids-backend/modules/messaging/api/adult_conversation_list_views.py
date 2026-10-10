"""Bandeja REST de chats CHILD_ADULT del adulto autenticado."""

from rest_framework import serializers, status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from modules.contacts.permissions import IsActiveAccount
from modules.messaging.adult_conversation_list_services import (
    get_adult_conversation_page,
)
from modules.messaging.api.serializers import StrictInputSerializer
from modules.messaging.api.views import MessagingAPIView, _translate_domain_call


class AdultConversationListQuerySerializer(StrictInputSerializer):
    cursor = serializers.CharField(required=False, allow_blank=False)


class AdultConversationListOutputSerializer(serializers.Serializer):
    conversation_id = serializers.UUIDField(read_only=True)
    child_id = serializers.UUIDField(read_only=True)
    child_alias = serializers.CharField(read_only=True)
    communication_enabled = serializers.BooleanField(read_only=True)
    created_at = serializers.DateTimeField(read_only=True)
    last_message_at = serializers.DateTimeField(read_only=True, allow_null=True)


class AdultConversationListView(MessagingAPIView):
    """ADULT-only: autorización efectiva, no historial de tutelas revocadas."""

    permission_classes = (IsAuthenticated, IsActiveAccount)
    messaging_rate_scope = "read"

    def get(self, request):
        query = AdultConversationListQuerySerializer(data=request.query_params)
        query.is_valid(raise_exception=True)
        page = _translate_domain_call(
            get_adult_conversation_page,
            adult=request.user,
            cursor=query.validated_data.get("cursor"),
        )
        return Response(
            {
                "results": AdultConversationListOutputSerializer(
                    page.results, many=True,
                ).data,
                "next_cursor": page.next_cursor,
                "has_more": page.has_more,
            },
            status=status.HTTP_200_OK,
        )
