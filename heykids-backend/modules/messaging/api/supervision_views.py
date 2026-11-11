
"""M4.5 — API HTTP de supervisión parental.

Superficie exclusivamente de lectura, protegida por feature flag.

No concede permisos de envío ni altera la autorización de los
participantes de las conversaciones.
"""

from django.conf import settings

from rest_framework import serializers, status
from rest_framework.exceptions import APIException, NotFound
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from modules.accounts.permissions import IsAdult
from modules.contacts.permissions import IsActiveAccount

from modules.messaging.api.exceptions import (
    MessagingFeatureDisabledAPIError,
)
from modules.messaging.api.serializers import (
    ConversationListQuerySerializer,
    EmptyQuerySerializer,
    MessageHistoryQuerySerializer,
)
from modules.messaging.api.views import (
    MessagingAPIView,
    _translate_domain_call,
)
from modules.messaging.supervision_services import (
    get_supervised_conversation,
    get_supervised_conversation_page,
    get_supervised_message_page,
)


class SupervisedConversationOutputSerializer(serializers.Serializer):
    id = serializers.UUIDField(read_only=True)
    conversation_type = serializers.CharField(read_only=True)
    counterpart_alias = serializers.CharField(read_only=True)
    created_at = serializers.DateTimeField(read_only=True)
    last_message_at = serializers.DateTimeField(
        read_only=True,
        allow_null=True,
    )


class SupervisedMessageOutputSerializer(serializers.Serializer):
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

    sender_id = serializers.UUIDField(
        source="message.sender_id",
        read_only=True,
    )

    body = serializers.CharField(
        source="message.body",
        read_only=True,
    )

    created_at = serializers.DateTimeField(
        source="message.created_at",
        read_only=True,
    )

    cursor = serializers.CharField(read_only=True)


class SupervisionAPIView(MessagingAPIView):
    """Base HTTP exclusiva para tutores adultos."""

    permission_classes = (
        IsAuthenticated,
        IsActiveAccount,
        IsAdult,
    )

    messaging_rate_scope = "read"

    def initial(self, request, *args, **kwargs):
        if not getattr(settings, "M45_SUPERVISION_API_ENABLED", False):
            # La flag apagada solo es distinguible para adultos
            # autenticados, activos y autorizados por los permisos
            # generales de esta vista.
            #
            # No se comprueba aquí ninguna tutela o conversación.
            # Los clientes anónimos, inválidos, inactivos o CHILD
            # siguen recibiendo una respuesta opaca.
            try:
                self.perform_authentication(request)
                self.check_permissions(request)
            except APIException:
                raise NotFound() from None

            raise MessagingFeatureDisabledAPIError()

        return super().initial(request, *args, **kwargs)


class SupervisedConversationListView(SupervisionAPIView):

    def get(self, request, child_id):
        query = ConversationListQuerySerializer(
            data=request.query_params,
        )
        query.is_valid(raise_exception=True)

        page = _translate_domain_call(
            get_supervised_conversation_page,
            guardian=request.user,
            child_id=child_id,
            cursor=query.validated_data.get("cursor"),
        )

        return Response(
            {
                "results": SupervisedConversationOutputSerializer(
                    page.results,
                    many=True,
                ).data,
                "next_cursor": page.next_cursor,
                "has_more": page.has_more,
            },
            status=status.HTTP_200_OK,
        )


class SupervisedConversationDetailView(SupervisionAPIView):

    def get(self, request, child_id, conversation_id):
        query = EmptyQuerySerializer(
            data=request.query_params,
        )
        query.is_valid(raise_exception=True)

        conversation = _translate_domain_call(
            get_supervised_conversation,
            guardian=request.user,
            child_id=child_id,
            conversation_id=conversation_id,
        )

        return Response(
            SupervisedConversationOutputSerializer(
                conversation,
            ).data,
            status=status.HTTP_200_OK,
        )


class SupervisedConversationMessagesView(SupervisionAPIView):

    def get(self, request, child_id, conversation_id):
        query = MessageHistoryQuerySerializer(
            data=request.query_params,
        )
        query.is_valid(raise_exception=True)

        params = query.validated_data

        page = _translate_domain_call(
            get_supervised_message_page,
            guardian=request.user,
            child_id=child_id,
            conversation_id=conversation_id,
            before=params.get("before"),
            after=params.get("after"),
            limit=params["limit"],
        )

        return Response(
            {
                "results": SupervisedMessageOutputSerializer(
                    page.results,
                    many=True,
                ).data,
                "next_cursor": page.next_cursor,
                "has_more": page.has_more,
            },
            status=status.HTTP_200_OK,
        )