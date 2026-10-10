"""API de discovery de contrapartes adultas de un CHILD."""

from rest_framework import serializers, status
from rest_framework.response import Response

from modules.messaging.adult_counterpart_services import get_adult_counterpart_page
from modules.messaging.api.serializers import StrictInputSerializer
from modules.messaging.api.views import MessagingAPIView, _translate_domain_call


class AdultCounterpartListQuerySerializer(StrictInputSerializer):
    cursor = serializers.CharField(required=False, allow_blank=False)


class AdultCounterpartOutputSerializer(serializers.Serializer):
    adult_id = serializers.UUIDField(read_only=True)
    alias = serializers.CharField(read_only=True)
    conversation_id = serializers.UUIDField(read_only=True, allow_null=True)
    communication_enabled = serializers.BooleanField(read_only=True)
    last_message_at = serializers.DateTimeField(read_only=True, allow_null=True)


class AdultCounterpartListView(MessagingAPIView):
    """Sólo CHILD autenticado; hereda throttling y Cache-Control no-store."""

    messaging_rate_scope = "read"

    def get(self, request):
        query = AdultCounterpartListQuerySerializer(data=request.query_params)
        query.is_valid(raise_exception=True)
        page = _translate_domain_call(
            get_adult_counterpart_page,
            child=request.user,
            cursor=query.validated_data.get("cursor"),
        )
        return Response(
            {
                "results": AdultCounterpartOutputSerializer(page.results, many=True).data,
                "next_cursor": page.next_cursor,
                "has_more": page.has_more,
            },
            status=status.HTTP_200_OK,
        )
