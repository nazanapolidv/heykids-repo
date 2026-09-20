from rest_framework import status
from rest_framework.exceptions import (
    NotFound,
    PermissionDenied,
    ValidationError,
)
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from modules.accounts.permissions import IsAdult
from modules.families.exceptions import (
    FamilyAccessDeniedError,
    FamilyCreatorNotEligibleError,
    FamilyHasActiveChildrenError,
    FamilyHasPendingInvitationsError,
    FamilyNotActiveError,
    FamilyRequiresAdultMemberError,
    GuardianInvitationAcceptanceConflictError,
    GuardianInvitationAlreadyPendingError,
    GuardianInvitationEligibilityError,
    GuardianInvitationExpiredError,
    GuardianInvitationNotPendingError,
    GuardianInvitationRecipientRequiredError,
    PrimaryGuardianCannotLeaveError,
    PrimaryGuardianRequiredError,
    PrimaryTransferTargetNotEligibleError,
    SecondaryGuardianRequiredError,
    GuardianMinimumRequiredError,
)
from modules.families.selectors import (
    get_child_for_guardian,
    get_family_for_active_member,
    get_guardian_invitation_for_active_member,
    get_guardian_relationship_for_child,
    get_received_guardian_invitation,
    is_current_primary_guardian,
    list_children_for_guardian,
    list_families_for_adult,
    list_guardians_for_child,
    list_pending_guardian_invitations_for_child,
    list_received_pending_guardian_invitations,
)
from modules.families.services import (
    accept_guardian_invitation,
    archive_family,
    cancel_guardian_invitation,
    leave_family,
    reject_guardian_invitation,
    revoke_secondary_guardian,
    transfer_primary_guardian,
)

from .exceptions import ConflictError
from .serializers import (
    ChildCreateSerializer,
    ChildSerializer,
    FamilyCreateSerializer,
    FamilySerializer,
    FamilyUpdateSerializer,
    GuardianInvitationCreateSerializer,
    GuardianInvitationSerializer,
    GuardianRelationshipSerializer,
    TransferPrimarySerializer,
)


class FamilyListCreateView(APIView):
    """
    Lista las Families visibles para el adulto autenticado
    y permite crear una nueva Family.
    """

    permission_classes = (
        IsAuthenticated,
        IsAdult,
    )

    def get(self, request):
        families = list_families_for_adult(
            user=request.user,
        )

        serializer = FamilySerializer(
            families,
            many=True,
        )

        return Response(
            serializer.data,
            status=status.HTTP_200_OK,
        )

    def post(self, request):
        serializer = FamilyCreateSerializer(
            data=request.data,
            context={
                "actor": request.user,
            },
        )

        serializer.is_valid(
            raise_exception=True
        )

        try:
            family = serializer.save()

        except FamilyCreatorNotEligibleError as exc:
            raise PermissionDenied(
                detail=str(exc)
            ) from exc

        return Response(
            FamilySerializer(family).data,
            status=status.HTTP_201_CREATED,
        )


class FamilyDetailView(APIView):
    """
    Recupera o modifica una Family dentro del alcance del
    adulto autenticado.

    Los recursos inexistentes y los que están fuera del scope
    producen la misma respuesta 404.
    """

    permission_classes = (
        IsAuthenticated,
        IsAdult,
    )

    def _get_family(self, *, family_id, user):
        family = get_family_for_active_member(
            family_id=family_id,
            user=user,
        )

        if family is None:
            raise NotFound(
                detail="Family no encontrada."
            )

        return family

    def get(self, request, family_id):
        family = self._get_family(
            family_id=family_id,
            user=request.user,
        )

        return Response(
            FamilySerializer(family).data,
            status=status.HTTP_200_OK,
        )

    def patch(self, request, family_id):
        family = self._get_family(
            family_id=family_id,
            user=request.user,
        )

        serializer = FamilyUpdateSerializer(
            family,
            data=request.data,
            partial=True,
            context={
                "actor": request.user,
            },
        )

        serializer.is_valid(
            raise_exception=True
        )

        try:
            family = serializer.save()

        except FamilyAccessDeniedError as exc:
            raise NotFound(
                detail="Family no encontrada."
            ) from exc

        except FamilyNotActiveError as exc:
            raise ConflictError(
                detail=str(exc)
            ) from exc

        return Response(
            FamilySerializer(family).data,
            status=status.HTTP_200_OK,
        )

class FamilyArchiveView(APIView):
    """
    Archiva una Family activa.

    Solo puede realizarlo un adulto que conserve Membership ACTIVE.
    La operación entra en conflicto si existen menores activos,
    invitaciones pendientes o la Family ya no está activa.
    """

    permission_classes = (
        IsAuthenticated,
        IsAdult,
    )

    def post(self, request, family_id):
        family = get_family_for_active_member(
            family_id=family_id,
            user=request.user,
        )

        if family is None:
            raise NotFound(
                detail="Family no encontrada."
            )

        try:
            family = archive_family(
                family=family,
                actor=request.user,
            )

        except FamilyAccessDeniedError as exc:
            raise NotFound(
                detail="Family no encontrada."
            ) from exc

        except (
            FamilyNotActiveError,
            FamilyHasActiveChildrenError,
            FamilyHasPendingInvitationsError,
        ) as exc:
            raise ConflictError(
                detail=str(exc)
            ) from exc

        return Response(
            FamilySerializer(family).data,
            status=status.HTTP_200_OK,
        )


class FamilyLeaveView(APIView):
    """
    Permite que un adulto abandone una Family.

    El adulto no puede abandonar mientras sea PRIMARY de algún
    menor activo ni cuando su salida dejaría la Family sin adultos.
    """

    permission_classes = (
        IsAuthenticated,
        IsAdult,
    )

    def post(self, request, family_id):
        family = get_family_for_active_member(
            family_id=family_id,
            user=request.user,
        )

        if family is None:
            raise NotFound(
                detail="Family no encontrada."
            )

        try:
            leave_family(
                family=family,
                actor=request.user,
            )

        except FamilyAccessDeniedError as exc:
            raise NotFound(
                detail="Family no encontrada."
            ) from exc

        except (
            FamilyNotActiveError,
            PrimaryGuardianCannotLeaveError,
            FamilyRequiresAdultMemberError,
            GuardianMinimumRequiredError,
        ) as exc:
            raise ConflictError(
                detail=str(exc)
            ) from exc

        return Response(
            status=status.HTTP_204_NO_CONTENT,
        )

class FamilyChildrenView(APIView):
    """
    Lista los menores visibles para el tutor autenticado y permite
    crear una nueva identidad infantil dentro de la Family.

    GET:
        Solo devuelve CHILD sobre los que request.user mantiene una
        GuardianRelationship ACTIVE.

    POST:
        Cualquier adulto con FamilyMembership ACTIVE puede crear un
        CHILD. El dominio convierte al creador en PRIMARY.
    """

    permission_classes = (
        IsAuthenticated,
        IsAdult,
    )

    def _get_family(self, *, family_id, user):
        family = get_family_for_active_member(
            family_id=family_id,
            user=user,
        )

        if family is None:
            raise NotFound(
                detail="Family no encontrada."
            )

        return family

    def get(self, request, family_id):
        family = self._get_family(
            family_id=family_id,
            user=request.user,
        )

        children = list_children_for_guardian(
            family=family,
            guardian=request.user,
        )

        serializer = ChildSerializer(
            children,
            many=True,
        )

        return Response(
            serializer.data,
            status=status.HTTP_200_OK,
        )

    def post(self, request, family_id):
        family = self._get_family(
            family_id=family_id,
            user=request.user,
        )

        serializer = ChildCreateSerializer(
            data=request.data,
            context={
                "family": family,
                "actor": request.user,
            },
        )

        serializer.is_valid(
            raise_exception=True
        )

        try:
            child = serializer.save()

        except FamilyAccessDeniedError as exc:
            raise NotFound(
                detail="Family no encontrada."
            ) from exc

        except FamilyNotActiveError as exc:
            raise ConflictError(
                detail=str(exc)
            ) from exc

        return Response(
            ChildSerializer(child).data,
            status=status.HTTP_201_CREATED,
        )

class ChildGuardiansView(APIView):
    """
    Lista las tutelas ACTIVE de un CHILD.

    El requester debe ser un tutor ACTIVE del mismo menor.
    Una FamilyMembership por sí sola no permite acceder.
    """

    permission_classes = (
        IsAuthenticated,
        IsAdult,
    )

    def get(self, request, family_id, child_id):
        family = get_family_for_active_member(
            family_id=family_id,
            user=request.user,
        )

        if family is None:
            raise NotFound(
                detail="Family no encontrada."
            )

        child = get_child_for_guardian(
            family=family,
            child_id=child_id,
            guardian=request.user,
        )

        if child is None:
            raise NotFound(
                detail="Menor no encontrado."
            )

        relationships = list_guardians_for_child(
            family=family,
            child=child,
            requester=request.user,
        )

        return Response(
            GuardianRelationshipSerializer(
                relationships,
                many=True,
            ).data,
            status=status.HTTP_200_OK,
        )

class GuardianRevokeView(APIView):
    """
    Revoca una tutela SECONDARY activa.

    Solo el PRIMARY actual del CHILD puede realizar la operación.
    """

    permission_classes = (
        IsAuthenticated,
        IsAdult,
    )

    def post(
        self,
        request,
        family_id,
        child_id,
        relationship_id,
    ):
        family = get_family_for_active_member(
            family_id=family_id,
            user=request.user,
        )

        if family is None:
            raise NotFound(
                detail="Family no encontrada."
            )

        child = get_child_for_guardian(
            family=family,
            child_id=child_id,
            guardian=request.user,
        )

        if child is None:
            raise NotFound(
                detail="Menor no encontrado."
            )

        relationship = get_guardian_relationship_for_child(
            family=family,
            child=child,
            relationship_id=relationship_id,
        )

        if relationship is None:
            raise NotFound(
                detail="Tutela no encontrada."
            )

        try:
            relationship = revoke_secondary_guardian(
                family=family,
                child=child,
                relationship=relationship,
                actor=request.user,
            )

        except FamilyAccessDeniedError as exc:
            raise NotFound(
                detail="Family no encontrada."
            ) from exc

        except PrimaryGuardianRequiredError as exc:
            raise PermissionDenied(
                detail=str(exc)
            ) from exc

        except (
            FamilyNotActiveError,
            SecondaryGuardianRequiredError,
            GuardianMinimumRequiredError,
        ) as exc:
            raise ConflictError(
                detail=str(exc)
            ) from exc

        return Response(
            GuardianRelationshipSerializer(
                relationship
            ).data,
            status=status.HTTP_200_OK,
        )

class TransferPrimaryView(APIView):
    """
    Transfiere la tutela PRIMARY a un SECONDARY activo del mismo CHILD.
    """

    permission_classes = (
        IsAuthenticated,
        IsAdult,
    )

    def post(self, request, family_id, child_id):
        family = get_family_for_active_member(
            family_id=family_id,
            user=request.user,
        )

        if family is None:
            raise NotFound(
                detail="Family no encontrada."
            )

        child = get_child_for_guardian(
            family=family,
            child_id=child_id,
            guardian=request.user,
        )

        if child is None:
            raise NotFound(
                detail="Menor no encontrado."
            )

        serializer = TransferPrimarySerializer(
            data=request.data,
        )

        serializer.is_valid(
            raise_exception=True
        )

        target_relationship = (
            get_guardian_relationship_for_child(
                family=family,
                child=child,
                relationship_id=serializer.validated_data[
                    "relationship_id"
                ],
            )
        )

        if target_relationship is None:
            raise NotFound(
                detail="Tutela no encontrada."
            )

        try:
            relationship = transfer_primary_guardian(
                family=family,
                child=child,
                target_relationship=target_relationship,
                actor=request.user,
            )

        except FamilyAccessDeniedError as exc:
            raise NotFound(
                detail="Family no encontrada."
            ) from exc

        except PrimaryGuardianRequiredError as exc:
            raise PermissionDenied(
                detail=str(exc)
            ) from exc

        except (
            FamilyNotActiveError,
            PrimaryTransferTargetNotEligibleError,
        ) as exc:
            raise ConflictError(
                detail=str(exc)
            ) from exc

        return Response(
            GuardianRelationshipSerializer(
                relationship
            ).data,
            status=status.HTTP_200_OK,
        )

class ChildGuardianInvitationsView(APIView):
    """
    POST:
        El PRIMARY actual invita a un ADULT existente como SECONDARY.

    GET:
        El PRIMARY actual lista las invitaciones PENDING no vencidas
        asociadas al CHILD.
    """

    permission_classes = (
        IsAuthenticated,
        IsAdult,
    )

    def _get_context(self, *, family_id, child_id, user):
        family = get_family_for_active_member(
            family_id=family_id,
            user=user,
        )

        if family is None:
            raise NotFound(
                detail="Family no encontrada."
            )

        child = get_child_for_guardian(
            family=family,
            child_id=child_id,
            guardian=user,
        )

        if child is None:
            raise NotFound(
                detail="Menor no encontrado."
            )

        return family, child

    def get(self, request, family_id, child_id):
        family, child = self._get_context(
            family_id=family_id,
            child_id=child_id,
            user=request.user,
        )

        if not is_current_primary_guardian(
            family=family,
            child=child,
            guardian=request.user,
        ):
            raise PermissionDenied(
                detail=(
                    "Se requiere la tutela PRIMARY "
                    "del menor."
                )
            )

        invitations = (
            list_pending_guardian_invitations_for_child(
                family=family,
                child=child,
                requester=request.user,
            )
        )

        return Response(
            GuardianInvitationSerializer(
                invitations,
                many=True,
            ).data,
            status=status.HTTP_200_OK,
        )

    def post(self, request, family_id, child_id):
        family, child = self._get_context(
            family_id=family_id,
            child_id=child_id,
            user=request.user,
        )

        serializer = GuardianInvitationCreateSerializer(
            data=request.data,
            context={
                "family": family,
                "child": child,
                "actor": request.user,
            },
        )

        serializer.is_valid(
            raise_exception=True
        )

        try:
            invitation = serializer.save()

        except FamilyAccessDeniedError as exc:
            raise NotFound(
                detail="Family no encontrada."
            ) from exc

        except PrimaryGuardianRequiredError as exc:
            raise PermissionDenied(
                detail=str(exc)
            ) from exc

        except GuardianInvitationEligibilityError as exc:
            # Deliberadamente genérico para no permitir
            # enumeración de cuentas por email.
            raise ValidationError(
                {
                    "invitee_email": [
                        (
                            "No se pudo crear la invitación "
                            "con los datos proporcionados."
                        )
                    ]
                }
            ) from exc

        except GuardianInvitationAlreadyPendingError as exc:
            raise ConflictError(
                detail=str(exc)
            ) from exc

        except FamilyNotActiveError as exc:
            raise ConflictError(
                detail=str(exc)
            ) from exc

        return Response(
            GuardianInvitationSerializer(
                invitation
            ).data,
            status=status.HTTP_201_CREATED,
        )

class ReceivedGuardianInvitationsView(APIView):
    """
    Lista las invitaciones PENDING y no vencidas recibidas
    por el ADULT autenticado.
    """

    permission_classes = (
        IsAuthenticated,
        IsAdult,
    )

    def get(self, request):
        invitations = (
            list_received_pending_guardian_invitations(
                invitee=request.user,
            )
        )

        return Response(
            GuardianInvitationSerializer(
                invitations,
                many=True,
            ).data,
            status=status.HTTP_200_OK,
        )

class GuardianInvitationAcceptView(APIView):
    """
    Permite al destinatario aceptar una invitación.

    Crea o reactiva su FamilyMembership y genera una
    GuardianRelationship SECONDARY.
    """

    permission_classes = (
        IsAuthenticated,
        IsAdult,
    )

    def post(self, request, invitation_id):
        invitation = get_received_guardian_invitation(
            invitation_id=invitation_id,
            invitee=request.user,
        )

        if invitation is None:
            raise NotFound(
                detail="Invitación no encontrada."
            )

        try:
            relationship = accept_guardian_invitation(
                invitation=invitation,
                actor=request.user,
            )

        except GuardianInvitationRecipientRequiredError as exc:
            raise NotFound(
                detail="Invitación no encontrada."
            ) from exc

        except (
            GuardianInvitationNotPendingError,
            GuardianInvitationExpiredError,
            GuardianInvitationAcceptanceConflictError,
        ) as exc:
            raise ConflictError(
                detail=str(exc)
            ) from exc

        return Response(
            GuardianRelationshipSerializer(
                relationship
            ).data,
            status=status.HTTP_200_OK,
        )

class GuardianInvitationRejectView(APIView):
    """
    Permite al destinatario rechazar una invitación PENDING.
    """

    permission_classes = (
        IsAuthenticated,
        IsAdult,
    )

    def post(self, request, invitation_id):
        invitation = get_received_guardian_invitation(
            invitation_id=invitation_id,
            invitee=request.user,
        )

        if invitation is None:
            raise NotFound(
                detail="Invitación no encontrada."
            )

        try:
            invitation = reject_guardian_invitation(
                invitation=invitation,
                actor=request.user,
            )

        except GuardianInvitationRecipientRequiredError as exc:
            raise NotFound(
                detail="Invitación no encontrada."
            ) from exc

        except (
            GuardianInvitationNotPendingError,
            GuardianInvitationExpiredError,
            GuardianInvitationAcceptanceConflictError,
        ) as exc:
            raise ConflictError(
                detail=str(exc)
            ) from exc

        return Response(
            GuardianInvitationSerializer(
                invitation
            ).data,
            status=status.HTTP_200_OK,
        )

class GuardianInvitationCancelView(APIView):
    """
    Permite al PRIMARY actual cancelar una invitación PENDING.

    La autorización depende de la tutela actual y no del
    invited_by histórico.
    """

    permission_classes = (
        IsAuthenticated,
        IsAdult,
    )

    def post(self, request, invitation_id):
        invitation = (
            get_guardian_invitation_for_active_member(
                invitation_id=invitation_id,
                user=request.user,
            )
        )

        if invitation is None:
            raise NotFound(
                detail="Invitación no encontrada."
            )

        try:
            invitation = cancel_guardian_invitation(
                invitation=invitation,
                actor=request.user,
            )

        except FamilyAccessDeniedError as exc:
            raise NotFound(
                detail="Invitación no encontrada."
            ) from exc

        except PrimaryGuardianRequiredError as exc:
            raise PermissionDenied(
                detail=str(exc)
            ) from exc

        except (
            GuardianInvitationNotPendingError,
            GuardianInvitationExpiredError,
            GuardianInvitationAcceptanceConflictError,
        ) as exc:
            raise ConflictError(
                detail=str(exc)
            ) from exc

        return Response(
            GuardianInvitationSerializer(
                invitation
            ).data,
            status=status.HTTP_200_OK,
        )