from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework.pagination import PageNumberPagination

from modules.accounts.permissions import IsChild
from modules.contacts.exceptions import (
    ContactPairEligibilityError,
    ContactRequestConflictError,
    ContactRequestEligibilityError,
    ContactDiscoveryNotFoundError,
    DiscoveryTokenInvalidError,
    ContactDomainError,
)
from modules.contacts.permissions import IsActiveAccount
from modules.contacts.services import (
    discover_contact_by_alias,
    discover_contact_by_token,
    generate_discovery_token,
    create_contact_request_by_alias,
    create_contact_request_by_token,
    cancel_contact_request,
)
from modules.contacts.selectors import (
    list_received_contact_requests,
    list_sent_contact_requests,
)
from .exceptions import translate_contact_error
from .serializers import (
    AliasDiscoveryInputSerializer,
    ContactDiscoveryOutputSerializer,
    QRTokenInputSerializer,
    EmptyInputSerializer,
    ContactRequestByAliasInputSerializer,
    ContactRequestByQRInputSerializer,
    ContactRequestCreationOutputSerializer,
    ContactRequestHistoryOutputSerializer,
)
from .throttling import ContactsRateThrottle

class ContactsAPIView(APIView):
    """
    Base de las APIs de Contacts.

    Evita que las respuestas controladas de la API,
    incluidas las de error, sean almacenadas en caché.
    """

    def finalize_response(self, request, response, *args, **kwargs):
        response = super().finalize_response(
            request,
            response,
            *args,
            **kwargs,
        )
        response["Cache-Control"] = "no-store, no-cache, max-age=0"
        response["Pragma"] = "no-cache"
        return response

class DiscoveryQRView(ContactsAPIView):
    """
    Genera un QR opaco para el CHILD autenticado.

    El token se devuelve únicamente al generarlo. Su hash,
    identidad interna y metadatos de seguridad no se exponen.
    """

    permission_classes = (
        IsAuthenticated,
        IsActiveAccount,
        IsChild,
    )
    throttle_classes = (ContactsRateThrottle,)
    contact_rate_scope = "discovery_issue"

    def post(self, request):
        serializer = EmptyInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        try:
            token, raw_token = generate_discovery_token(
                child=request.user,
            )
        except ContactDomainError as exc:
            raise translate_contact_error(exc) from exc

        response = Response(
            {
                "raw_token": raw_token,
                "expires_at": token.expires_at,
            },
            status=status.HTTP_201_CREATED,
        )

        response["Cache-Control"] = "no-store, no-cache, max-age=0"
        response["Pragma"] = "no-cache"

        return response

class DiscoveryAliasView(ContactsAPIView):
    """
    Busca un CHILD mediante alias exacto dentro del alcance
    autorizado del solicitante.
    """

    permission_classes = (
        IsAuthenticated,
        IsActiveAccount,
        IsChild,
    )
    throttle_classes = (ContactsRateThrottle,)
    contact_rate_scope = "discovery_alias"

    def post(self, request):
        serializer = AliasDiscoveryInputSerializer(
            data=request.data,
        )
        serializer.is_valid(raise_exception=True)

        try:
            target = discover_contact_by_alias(
                requester=request.user,
                alias=serializer.validated_data["alias"],
            )
        except ContactDomainError as exc:
            raise translate_contact_error(exc) from exc

        response = Response(
            ContactDiscoveryOutputSerializer(target).data,
            status=status.HTTP_200_OK,
        )
        response["Cache-Control"] = "no-store, no-cache, max-age=0"
        response["Pragma"] = "no-cache"

        return response

class DiscoveryQRResolveView(ContactsAPIView):
    """
    Resuelve un QR dentro del alcance autorizado del solicitante.

    No consume el token ni crea una solicitud de contacto.
    """

    permission_classes = (
        IsAuthenticated,
        IsActiveAccount,
        IsChild,
    )
    throttle_classes = (ContactsRateThrottle,)
    contact_rate_scope = "discovery_qr"

    def post(self, request):
        serializer = QRTokenInputSerializer(
            data=request.data,
        )
        serializer.is_valid(raise_exception=True)

        try:
            target = discover_contact_by_token(
                requester=request.user,
                raw_token=serializer.validated_data["raw_token"],
            )
        except ContactDomainError as exc:
            raise translate_contact_error(exc) from exc

        response = Response(
            ContactDiscoveryOutputSerializer(target).data,
            status=status.HTTP_200_OK,
        )
        response["Cache-Control"] = "no-store, no-cache, max-age=0"
        response["Pragma"] = "no-cache"

        return response

def _create_authorized_contact_request(
    *,
    requester,
    value,
    field_name,
    discovery_service,
    creation_service,
    unavailable_error,
):
    """
    Primero comprueba el discovery autorizado y después
    delega la creación al service transaccional existente.

    El discovery no es una autorización persistente:
    el service de creación debe volver a validar elegibilidad,
    bloqueos, duplicados y, para QR, estado del token.
    """

    arguments = {
        "requester": requester,
        field_name: value,
    }

    # Esta comprobación distingue al solicitante sin supervisión
    # de un target no disponible, sin exponer datos del target.
    discovery_service(**arguments)

    try:
        return creation_service(**arguments)
    except (
        ContactPairEligibilityError,
        ContactRequestEligibilityError,
        ContactRequestConflictError,
    ) as exc:
        # El estado puede haber cambiado después del discovery.
        # No revelamos si existe un bloqueo, solicitud pendiente
        # o relación activa mediante el error de creación.
        raise unavailable_error() from exc

class ContactRequestByAliasView(ContactsAPIView):
    """
    Crea una solicitud CHILD -> CHILD mediante alias exacto.
    No crea una relación ni habilita comunicación.
    """

    permission_classes = (
        IsAuthenticated,
        IsActiveAccount,
        IsChild,
    )
    throttle_classes = (ContactsRateThrottle,)
    contact_rate_scope = "request_alias"

    def post(self, request):
        serializer = ContactRequestByAliasInputSerializer(
            data=request.data,
        )
        serializer.is_valid(raise_exception=True)

        try:
            contact_request = _create_authorized_contact_request(
                requester=request.user,
                value=serializer.validated_data["alias"],
                field_name="alias",
                discovery_service=discover_contact_by_alias,
                creation_service=create_contact_request_by_alias,
                unavailable_error=ContactDiscoveryNotFoundError,
            )
        except ContactDomainError as exc:
            raise translate_contact_error(exc) from exc

        return Response(
            ContactRequestCreationOutputSerializer(
                contact_request
            ).data,
            status=status.HTTP_201_CREATED,
        )


class ContactRequestByQRView(ContactsAPIView):
    """
    Crea una solicitud CHILD -> CHILD mediante QR.

    El token se consume exclusivamente si el service
    completa exitosamente la creación.
    """

    permission_classes = (
        IsAuthenticated,
        IsActiveAccount,
        IsChild,
    )
    throttle_classes = (ContactsRateThrottle,)
    contact_rate_scope = "request_qr"

    def post(self, request):
        serializer = ContactRequestByQRInputSerializer(
            data=request.data,
        )
        serializer.is_valid(raise_exception=True)

        try:
            contact_request = _create_authorized_contact_request(
                requester=request.user,
                value=serializer.validated_data["raw_token"],
                field_name="raw_token",
                discovery_service=discover_contact_by_token,
                creation_service=create_contact_request_by_token,
                unavailable_error=DiscoveryTokenInvalidError,
            )
        except ContactDomainError as exc:
            raise translate_contact_error(exc) from exc

        return Response(
            ContactRequestCreationOutputSerializer(
                contact_request
            ).data,
            status=status.HTTP_201_CREATED,
        )

class ContactRequestPagination(PageNumberPagination):
    """
    Paginación fija para el historial infantil.
    """

    page_size = 20
    page_query_param = "page"
    page_size_query_param = None


class ContactRequestListBaseView(ContactsAPIView):
    """
    Base para consultas de solicitudes propias.
    """

    permission_classes = (
        IsAuthenticated,
        IsActiveAccount,
        IsChild,
    )
    throttle_classes = (ContactsRateThrottle,)
    contact_rate_scope = "read"
    pagination_class = ContactRequestPagination

    def _respond(self, request, queryset, *, direction):
        paginator = self.pagination_class()

        # El segundo criterio evita un orden ambiguo cuando
        # varias solicitudes tienen el mismo created_at.
        queryset = queryset.order_by("-created_at", "-pk")

        page = paginator.paginate_queryset(
            queryset,
            request,
            view=self,
        )

        serializer = ContactRequestHistoryOutputSerializer(
            page,
            many=True,
            context={"direction": direction},
        )

        return paginator.get_paginated_response(serializer.data)


class ContactRequestsSentView(ContactRequestListBaseView):
    """
    Historial de solicitudes iniciadas por el CHILD autenticado.
    """

    def get(self, request):
        queryset = list_sent_contact_requests(
            child=request.user,
        )

        return self._respond(
            request,
            queryset,
            direction="SENT",
        )


class ContactRequestsReceivedView(ContactRequestListBaseView):
    """
    Historial de solicitudes recibidas por el CHILD autenticado.
    """

    def get(self, request):
        queryset = list_received_contact_requests(
            child=request.user,
        )

        return self._respond(
            request,
            queryset,
            direction="RECEIVED",
        )


class ContactRequestCancelView(ContactsAPIView):
    """
    Cancela una solicitud PENDING iniciada por el propio CHILD.

    No exige supervisión vigente: el service permite esta
    operación de salida segura, pero requiere cuenta activa.
    """

    permission_classes = (
        IsAuthenticated,
        IsActiveAccount,
        IsChild,
    )
    throttle_classes = (ContactsRateThrottle,)
    contact_rate_scope = "mutation"

    def post(self, request, request_id):
        serializer = EmptyInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        try:
            contact_request = cancel_contact_request(
                requester=request.user,
                request_id=request_id,
            )
        except ContactDomainError as exc:
            raise translate_contact_error(exc) from exc

        return Response(
            ContactRequestHistoryOutputSerializer(
                contact_request,
                context={"direction": "SENT"},
            ).data,
            status=status.HTTP_200_OK,
        )