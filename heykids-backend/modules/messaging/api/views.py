from rest_framework import status
from rest_framework.exceptions import (
    APIException,
    AuthenticationFailed,
    MethodNotAllowed,
    NotAuthenticated,
    NotFound,
    PermissionDenied,
    Throttled,
    ValidationError,
)
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from modules.accounts.permissions import IsChild
from modules.contacts.permissions import IsActiveAccount
from modules.messaging.crypto import MessagingCryptoError
from modules.moderation.exceptions import ModerationDomainError
from modules.messaging.exceptions import (
    MessagingDomainError,
)
from modules.messaging.pagination import (
    MessagePageItem,
    encode_message_cursor,
)
from modules.messaging.read_services import (
    get_conversation_for_child,
    get_conversation_page_for_child,
    get_message_for_child,
    get_message_page_for_child,
)
from modules.messaging.services import (
    resolve_conversation,
    send_message,
)
from modules.messaging.ws_auth import (
    WSTicketAccessExpiredError,
    WSTicketUnavailableError,
    issue_ws_ticket,
)

from .exceptions import (
    MessagingAPIException,
    translate_messaging_error,
)
from .throttling import (
    MessagingRateThrottle,
    consume_messaging_operation_quota,
)

from .serializers import (
    ConversationListQuerySerializer,
    ConversationOutputSerializer,
    EmptyQuerySerializer,
    MessageHistoryQuerySerializer,
    MessageOutputSerializer,
    ResolveConversationInputSerializer,
    SendMessageInputSerializer,
    WSTicketIssueInputSerializer,
    WSTicketOutputSerializer,
)


class MessagingAPIView(APIView):
    """
    Base HTTP de Messaging.

    Todas las operaciones M4 actuales son CHILD-only y
    todas las respuestas son no-cache.
    """

    permission_classes = (
        IsAuthenticated,
        IsActiveAccount,
        IsChild,
    )
    throttle_classes = (
        MessagingRateThrottle,
    )

    messaging_rate_scope = None

    def get_messaging_rate_scope(
        self,
        request,
    ):
        if self.messaging_rate_scope is None:
            raise RuntimeError(
                "La view no declaró messaging_rate_scope."
            )

        return self.messaging_rate_scope

    def finalize_response(
        self,
        request,
        response,
        *args,
        **kwargs,
    ):
        response = super().finalize_response(
            request,
            response,
            *args,
            **kwargs,
        )

        response[
            "Cache-Control"
        ] = "no-store, no-cache, max-age=0"
        response["Pragma"] = "no-cache"

        return response

    def handle_exception(self, exc):
        """
        Envelope externo M4:

        {
            "error": {
                "code": "...",
                "detail": "...",
                "fields": {...}
            }
        }
        """

        response = super().handle_exception(exc)

        if response is None:
            return response

        fields = None

        if isinstance(exc, ValidationError):
            code = "invalid_request"
            detail = "La solicitud no es válida."

            if isinstance(exc.detail, dict):
                fields = exc.detail
            else:
                fields = {
                    "non_field_errors": exc.detail
                }

        elif isinstance(
            exc,
            (NotAuthenticated, AuthenticationFailed),
        ):
            code = "authentication_failed"
            detail = (
                "Autenticación requerida o inválida."
            )

        elif isinstance(exc, PermissionDenied):
            code = "role_not_allowed"
            detail = "La operación no está habilitada."

        elif isinstance(exc, MethodNotAllowed):
            code = "method_not_allowed"
            detail = "Método HTTP no permitido."

        elif isinstance(exc, Throttled):
            code = "rate_limited"
            detail = (
                "Demasiadas solicitudes. "
                "Intentá nuevamente más tarde."
            )

        elif isinstance(exc, NotFound):
            code = "resource_not_found"
            detail = "Recurso no encontrado."

        elif isinstance(exc, MessagingAPIException):
            code = exc.messaging_code
            detail = str(exc.detail)

        else:
            # Conserva el status producido por DRF, pero no
            # expone detalles internos.
            code = "internal_error"
            detail = "No se pudo completar la operación."

        payload = {
            "code": code,
            "detail": detail,
        }

        if fields is not None:
            payload["fields"] = fields

        response.data = {
            "error": payload
        }

        return response


def _translate_domain_call(callable_, *args, **kwargs):
    try:
        return callable_(
            *args,
            **kwargs,
        )
    except (
        MessagingDomainError,
        MessagingCryptoError,
        ModerationDomainError,
    ) as exc:
        raise translate_messaging_error(exc) from exc


class ConversationResolveView(
    MessagingAPIView
):
    messaging_rate_scope = "conversation_resolve"
    def post(self, request):
        serializer = (
            ResolveConversationInputSerializer(
                data=request.data,
            )
        )
        serializer.is_valid(
            raise_exception=True
        )

        result = _translate_domain_call(
            resolve_conversation,
            child=request.user,
            relationship_id=(
                serializer.validated_data[
                    "relationship_id"
                ]
            ),
        )

        view = _translate_domain_call(
            get_conversation_for_child,
            child=request.user,
            conversation_id=result.conversation.pk,
        )

        return Response(
            ConversationOutputSerializer(
                view
            ).data,
            status=(
                status.HTTP_201_CREATED
                if result.created
                else status.HTTP_200_OK
            ),
        )


class ConversationListView(
    MessagingAPIView
):
    messaging_rate_scope = "read"
    def get(self, request):
        query = ConversationListQuerySerializer(
            data=request.query_params
        )
        query.is_valid(
            raise_exception=True
        )

        page = _translate_domain_call(
            get_conversation_page_for_child,
            child=request.user,
            cursor=query.validated_data.get(
                "cursor"
            ),
        )

        return Response(
            {
                "results": (
                    ConversationOutputSerializer(
                        page.results,
                        many=True,
                    ).data
                ),
                "next_cursor": page.next_cursor,
                "has_more": page.has_more,
            },
            status=status.HTTP_200_OK,
        )


class ConversationDetailView(
    MessagingAPIView
):
    messaging_rate_scope = "read"
    def get(
        self,
        request,
        conversation_id,
    ):
        query = EmptyQuerySerializer(
            data=request.query_params
        )
        query.is_valid(
            raise_exception=True
        )

        view = _translate_domain_call(
            get_conversation_for_child,
            child=request.user,
            conversation_id=conversation_id,
        )

        return Response(
            ConversationOutputSerializer(
                view
            ).data,
            status=status.HTTP_200_OK,
        )


class ConversationMessagesView(
    MessagingAPIView
):
    def get_messaging_rate_scope(
        self,
        request,
    ):
        if request.method == "GET":
            return "read"

        if request.method == "POST":
            return "message_create"

        raise RuntimeError(
            "Método HTTP sin scope de Messaging."
        )
    def get(
        self,
        request,
        conversation_id,
    ):
        query = MessageHistoryQuerySerializer(
            data=request.query_params
        )
        query.is_valid(
            raise_exception=True
        )

        page = _translate_domain_call(
            get_message_page_for_child,
            child=request.user,
            conversation_id=conversation_id,
            before=query.validated_data.get(
                "before"
            ),
            after=query.validated_data.get(
                "after"
            ),
            limit=query.validated_data[
                "limit"
            ],
        )

        return Response(
            {
                "results": (
                    MessageOutputSerializer(
                        page.results,
                        many=True,
                    ).data
                ),
                "next_cursor": page.next_cursor,
                "has_more": page.has_more,
            },
            status=status.HTTP_200_OK,
        )

    def post(
        self,
        request,
        conversation_id,
    ):
        serializer = SendMessageInputSerializer(
            data=request.data
        )
        serializer.is_valid(
            raise_exception=True
        )

        def consume_create_quota():
            consume_messaging_operation_quota(
                scope="message_create",
                user_id=request.user.pk,
                origin=request.META.get(
                    "REMOTE_ADDR",
                    "",
                ),
                include_global=False,
            )

        result = _translate_domain_call(
            send_message,
            conversation_id=conversation_id,
            sender=request.user,
            body=serializer.validated_data[
                "body"
            ],
            client_message_id=(
                serializer.validated_data[
                    "client_message_id"
                ]
            ),
            before_create=consume_create_quota,
        )

        view = _translate_domain_call(
            get_message_for_child,
            child=request.user,
            conversation_id=conversation_id,
            message_id=result.message.pk,
        )

        item = MessagePageItem(
            message=view,
            cursor=encode_message_cursor(
                conversation_id=(
                    result.message.conversation_id
                ),
                sequence=result.message.sequence,
                message_id=result.message.pk,
            ),
        )

        return Response(
            MessageOutputSerializer(
                item
            ).data,
            status=(
                status.HTTP_201_CREATED
                if result.created
                else status.HTTP_200_OK
            ),
        )


class WSTicketView(
    MessagingAPIView
):
    messaging_rate_scope = "ws_ticket_issue"

    def post(self, request):
        serializer = WSTicketIssueInputSerializer(
            data=request.data
        )
        serializer.is_valid(
            raise_exception=True
        )

        try:
            access_expires_at = int(
                request.auth["exp"]
            )
        except (
            TypeError,
            ValueError,
            KeyError,
        ) as exc:
            raise AuthenticationFailed(
                "Credencial Access inválida."
            ) from exc

        try:
            ticket = issue_ws_ticket(
                user_id=request.user.pk,
                access_expires_at=(
                    access_expires_at
                ),
            )
        except WSTicketAccessExpiredError as exc:
            raise AuthenticationFailed(
                "Credencial Access vencida."
            ) from exc
        except WSTicketUnavailableError as exc:
            from .exceptions import (
                MessagingServiceUnavailableAPIError,
            )

            raise (
                MessagingServiceUnavailableAPIError()
            ) from exc

        return Response(
            WSTicketOutputSerializer(
                ticket
            ).data,
            status=status.HTTP_200_OK,
        )
