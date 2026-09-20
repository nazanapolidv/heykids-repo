"""M4.5.17C3: API dedicada de conversaciones CHILD_ADULT.

Mantiene intactos los endpoints M4 CHILD_CHILD. La entrega WS va por separado:
no emitir tickets a adultos hasta conectar el delivery con el mismo permiso.
"""
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework import serializers

from modules.contacts.permissions import IsActiveAccount
from modules.messaging.adult_conversation_services import resolve_child_adult_conversation
from modules.messaging.adult_message_services import (
    get_child_adult_message_page, send_child_adult_message,
)
from modules.messaging.dto import MessageView
from modules.messaging.pagination import (
    MessagePageItem, encode_message_cursor,
)
from modules.messaging.api.serializers import MessageHistoryQuerySerializer
from modules.messaging.api.serializers import (
    StrictInputSerializer, SendMessageInputSerializer, MessageOutputSerializer,
)
from modules.messaging.api.throttling import consume_messaging_operation_quota
from modules.messaging.api.views import MessagingAPIView, _translate_domain_call


class AdultConversationResolveInputSerializer(StrictInputSerializer):
    adult_id = serializers.UUIDField()


def _as_page_item(message):
    return MessagePageItem(
        message=message,
        cursor=encode_message_cursor(
            conversation_id=message.conversation_id,
            sequence=message.sequence,
            message_id=message.id,
        ),
    )


class AdultConversationResolveView(MessagingAPIView):
    """CHILD-only: recuperar su referencia histórica o crearla con permiso actual."""
    messaging_rate_scope = "conversation_resolve"

    def post(self, request):
        payload = AdultConversationResolveInputSerializer(data=request.data)
        payload.is_valid(raise_exception=True)
        result = _translate_domain_call(
            resolve_child_adult_conversation,
            child=request.user,
            adult_id=payload.validated_data["adult_id"],
        )
        return Response(
            {
                "id": result.conversation.pk,
                "conversation_type": result.conversation.conversation_type,
                "created_at": result.conversation.created_at,
            },
            status=status.HTTP_201_CREATED if result.created else status.HTTP_200_OK,
        )


class AdultConversationMessagesView(MessagingAPIView):
    """Lectura keyset del historial; SEND conserva su control independiente."""
    permission_classes = (IsAuthenticated, IsActiveAccount)

    def get_messaging_rate_scope(self, request):
        if request.method == "GET":
            return "read"
        if request.method == "POST":
            return "message_create"
        raise RuntimeError("Método HTTP sin scope de Messaging.")

    def get(self, request, conversation_id):
        query = MessageHistoryQuerySerializer(data=request.query_params)
        query.is_valid(raise_exception=True)
        params = query.validated_data
        page = _translate_domain_call(
            get_child_adult_message_page,
            conversation_id=conversation_id, actor=request.user,
            before=params.get('before'), after=params.get('after'),
            limit=params['limit'],
        )
        return Response(
            {
                'results': MessageOutputSerializer(page.results, many=True).data,
                'next_cursor': page.next_cursor,
                'has_more': page.has_more,
            },
            status=status.HTTP_200_OK,
        )

    def post(self, request, conversation_id):
        payload = SendMessageInputSerializer(data=request.data)
        payload.is_valid(raise_exception=True)
        params = payload.validated_data

        def consume_create_quota():
            consume_messaging_operation_quota(
                scope="message_create", user_id=request.user.pk,
                origin=request.META.get("REMOTE_ADDR", ""), include_global=False,
            )

        result = _translate_domain_call(
            send_child_adult_message,
            conversation_id=conversation_id,
            sender=request.user,
            body=params["body"],
            client_message_id=params["client_message_id"],
            before_create=consume_create_quota,
        )
        # El cuerpo proviene del payload ya normalizado, no es necesario hacer
        # una segunda lectura que podría ser revocada entre SEND y response.
        view = MessageView(
            id=result.message.pk,
            conversation_id=result.message.conversation_id,
            sequence=result.message.sequence,
            body=params["body"],
            sent_by_me=True,
            client_message_id=result.message.client_message_id,
            created_at=result.message.created_at,
        )
        return Response(
            MessageOutputSerializer(_as_page_item(view)).data,
            status=status.HTTP_201_CREATED if result.created else status.HTTP_200_OK,
        )
