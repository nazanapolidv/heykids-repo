from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from modules.accounts.permissions import IsChild
from modules.contacts.exceptions import ContactDomainError
from modules.contacts.permissions import IsActiveAccount
from modules.contacts.services import (
    discover_contact_by_alias,
    discover_contact_by_token,
    generate_discovery_token,
)

from .exceptions import translate_contact_error
from .serializers import (
    AliasDiscoveryInputSerializer,
    ContactDiscoveryOutputSerializer,
    QRTokenInputSerializer,
    EmptyInputSerializer,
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