from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.exceptions import NotFound
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework.pagination import PageNumberPagination

from modules.contacts.models import ContactApprovalDecision
from modules.accounts.permissions import IsAdult, IsChild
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
    decide_contact_request,
    block_contact,
    resolve_contact_block,
    revoke_contact_relationship,
)
from modules.contacts.selectors import (
    list_received_contact_requests,
    list_sent_contact_requests,
    get_contact_approval_for_guardian,
    list_pending_contact_approvals_for_guardian,
    list_contacts_for_child,
    get_child_for_guardian_supervision,
    list_contact_blocks_for_guardian,
    list_contact_relationships_for_guardian,
    list_contact_requests_for_guardian,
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
    ContactApprovalOutputSerializer,
    ContactBlockInputSerializer,
    ContactBlockOutputSerializer,
    ContactRelationshipOutputSerializer,
    GuardianContactBlockOutputSerializer,
    GuardianContactRelationshipOutputSerializer,
    GuardianContactRequestOutputSerializer,
    ContactBlockManagementOutputSerializer,
    ContactRelationshipManagementOutputSerializer,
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

class ContactApprovalsPendingView(ContactsAPIView):
    """
    Lista las aprobaciones pendientes actualmente visibles
    y accionables por el PRIMARY autenticado.
    """

    permission_classes = (
        IsAuthenticated,
        IsActiveAccount,
        IsAdult,
    )
    throttle_classes = (ContactsRateThrottle,)
    contact_rate_scope = "read"
    pagination_class = ContactRequestPagination

    def get(self, request):
        queryset = (
            list_pending_contact_approvals_for_guardian(
                guardian=request.user,
            )
            .order_by("created_at", "pk")
        )

        paginator = self.pagination_class()
        page = paginator.paginate_queryset(
            queryset,
            request,
            view=self,
        )

        serializer = ContactApprovalOutputSerializer(
            page,
            many=True,
        )

        return paginator.get_paginated_response(
            serializer.data
        )


class ContactApprovalDecisionBaseView(ContactsAPIView):
    """
    Base para aprobar o rechazar una ContactApproval.

    El selector comprueba alcance de lectura.
    El service realiza la autorización PRIMARY definitiva
    y toda la transición transaccional.
    """

    permission_classes = (
        IsAuthenticated,
        IsActiveAccount,
        IsAdult,
    )
    throttle_classes = (ContactsRateThrottle,)
    contact_rate_scope = "decision"

    decision = None

    def post(self, request, approval_id):
        serializer = EmptyInputSerializer(
            data=request.data,
        )
        serializer.is_valid(raise_exception=True)

        approval = get_contact_approval_for_guardian(
            guardian=request.user,
            approval_id=approval_id,
        )

        if approval is None:
            raise NotFound("Recurso no encontrado.")

        try:
            decide_contact_request(
                guardian=request.user,
                approval_id=approval.pk,
                decision=self.decision,
            )
        except ContactDomainError as exc:
            raise translate_contact_error(exc) from exc

        approval.refresh_from_db()

        return Response(
            ContactApprovalOutputSerializer(
                approval
            ).data,
            status=status.HTTP_200_OK,
        )


class ContactApprovalApproveView(
    ContactApprovalDecisionBaseView
):
    decision = ContactApprovalDecision.APPROVED


class ContactApprovalRejectView(
    ContactApprovalDecisionBaseView
):
    decision = ContactApprovalDecision.REJECTED

class ContactListView(ContactsAPIView):
    """
    Lista las relaciones de contacto ACTIVE del CHILD.

    Una relación puede continuar visible aunque exista un
    bloqueo. communication_enabled refleja la autorización
    efectiva actual sin revelar la causa.
    """

    permission_classes = (
        IsAuthenticated,
        IsActiveAccount,
        IsChild,
    )
    throttle_classes = (ContactsRateThrottle,)
    contact_rate_scope = "read"
    pagination_class = ContactRequestPagination

    def get(self, request):
        queryset = (
            list_contacts_for_child(
                child=request.user,
            )
            .order_by("-created_at", "-pk")
        )

        paginator = self.pagination_class()
        page = paginator.paginate_queryset(
            queryset,
            request,
            view=self,
        )

        serializer = ContactRelationshipOutputSerializer(
            page,
            many=True,
            context={"child": request.user},
        )

        return paginator.get_paginated_response(
            serializer.data
        )


class ContactRelationshipBlockView(ContactsAPIView):
    """
    Permite al CHILD bloquear inmediatamente una relación propia.

    La relación permanece ACTIVE; el bloqueo impide
    bilateralmente la comunicación.
    """

    permission_classes = (
        IsAuthenticated,
        IsActiveAccount,
        IsChild,
    )
    throttle_classes = (ContactsRateThrottle,)
    contact_rate_scope = "mutation"

    def post(self, request, relationship_id):
        serializer = ContactBlockInputSerializer(
            data=request.data,
        )
        serializer.is_valid(raise_exception=True)

        try:
            block = block_contact(
                blocker=request.user,
                relationship_id=relationship_id,
                reason=serializer.validated_data["reason"],
            )
        except ContactDomainError as exc:
            raise translate_contact_error(exc) from exc

        return Response(
            ContactBlockOutputSerializer(block).data,
            status=status.HTTP_201_CREATED,
        )

class GuardianChildSupervisionBaseView(ContactsAPIView):
    """
    Base para consultar historial de un CHILD supervisado.
    """

    permission_classes = (
        IsAuthenticated,
        IsActiveAccount,
        IsAdult,
    )
    throttle_classes = (ContactsRateThrottle,)
    contact_rate_scope = "read"
    pagination_class = ContactRequestPagination

    def get_child(self, request, child_id):
        child = get_child_for_guardian_supervision(
            guardian=request.user,
            child_id=child_id,
        )

        if child is None:
            raise NotFound("Recurso no encontrado.")

        return child

    def paginate(self, request, queryset, serializer_class, *, child):
        queryset = queryset.order_by(
            "-created_at",
            "-pk",
        )

        paginator = self.pagination_class()
        page = paginator.paginate_queryset(
            queryset,
            request,
            view=self,
        )

        serializer = serializer_class(
            page,
            many=True,
            context={"child": child},
        )

        return paginator.get_paginated_response(
            serializer.data
        )


class GuardianChildRequestsView(
    GuardianChildSupervisionBaseView
):
    def get(self, request, child_id):
        child = self.get_child(
            request,
            child_id,
        )

        queryset = list_contact_requests_for_guardian(
            guardian=request.user,
            child=child,
        )

        return self.paginate(
            request,
            queryset,
            GuardianContactRequestOutputSerializer,
            child=child,
        )


class GuardianChildRelationshipsView(
    GuardianChildSupervisionBaseView
):
    def get(self, request, child_id):
        child = self.get_child(
            request,
            child_id,
        )

        queryset = list_contact_relationships_for_guardian(
            guardian=request.user,
            child=child,
        )

        return self.paginate(
            request,
            queryset,
            GuardianContactRelationshipOutputSerializer,
            child=child,
        )


class GuardianChildBlocksView(
    GuardianChildSupervisionBaseView
):
    def get(self, request, child_id):
        child = self.get_child(
            request,
            child_id,
        )

        queryset = list_contact_blocks_for_guardian(
            guardian=request.user,
            child=child,
        )

        return self.paginate(
            request,
            queryset,
            GuardianContactBlockOutputSerializer,
            child=child,
        )

class ContactBlockResolveView(ContactsAPIView):
    """
    Resuelve un bloqueo mediante el PRIMARY vigente
    del CHILD que lo originó.
    """

    permission_classes = (
        IsAuthenticated,
        IsActiveAccount,
        IsAdult,
    )
    throttle_classes = (ContactsRateThrottle,)
    contact_rate_scope = "mutation"

    def post(self, request, block_id):
        serializer = EmptyInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        try:
            block = resolve_contact_block(
                guardian=request.user,
                block_id=block_id,
            )
        except ContactDomainError as exc:
            raise translate_contact_error(exc) from exc

        return Response(
            ContactBlockManagementOutputSerializer(block).data,
            status=status.HTTP_200_OK,
        )


class ContactRelationshipRevokeView(ContactsAPIView):
    """
    Revoca una relación ACTIVE mediante el PRIMARY
    vigente de cualquiera de sus dos CHILD.
    """

    permission_classes = (
        IsAuthenticated,
        IsActiveAccount,
        IsAdult,
    )
    throttle_classes = (ContactsRateThrottle,)
    contact_rate_scope = "mutation"

    def post(self, request, relationship_id):
        serializer = EmptyInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        try:
            relationship = revoke_contact_relationship(
                guardian=request.user,
                relationship_id=relationship_id,
            )
        except ContactDomainError as exc:
            raise translate_contact_error(exc) from exc

        return Response(
            ContactRelationshipManagementOutputSerializer(
                relationship
            ).data,
            status=status.HTTP_200_OK,
        )