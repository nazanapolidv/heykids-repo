"""M4.5: entrada HTTP para ADD; habilitación explícita por feature flag."""

from django.conf import settings
from rest_framework import serializers, status
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from modules.accounts.permissions import IsAdult
from modules.contacts.adult_add_services import (
    AdultAddError,
    AdultAddContextError,
    AdultAddInvalidTargetError,
    create_adult_contact_request,
    _current_family_scope,
)
from modules.contacts.adult_add_decision_services import (
    AdultAddDecisionError,
    AdultAddDecisionDenied,
    decide_adult_contact_guardian,
    decide_adult_contact_invitation,
)
from modules.contacts.adult_models import (
    AdultContactApprovalDecision,
    AdultContactRequest,
    AdultContactRequestOperation,
    AdultInvitationDecision,
)
from modules.contacts.adult_operation_services import (
    AdultOperationInvalidError,
    AdultOperationError,
    AdultOperationReplayDeniedError,
)
from modules.contacts.permissions import IsActiveAccount
from modules.contacts.api.serializers import StrictInputSerializer
from modules.contacts.api.throttling import ContactsRateThrottle
from modules.contacts.api.views import ContactsAPIView
from modules.contacts.api.exceptions import ConflictError


class AddInput(StrictInputSerializer):
    operation_id = serializers.UUIDField()
    family_id = serializers.UUIDField()
    child_id = serializers.UUIDField()
    adult_id = serializers.UUIDField()


class GuardianDecisionInput(StrictInputSerializer):
    operation_id = serializers.UUIDField()
    decision = serializers.ChoiceField(choices=AdultContactApprovalDecision.choices)


class InvitationDecisionInput(StrictInputSerializer):
    operation_id = serializers.UUIDField()
    decision = serializers.ChoiceField(choices=[
        AdultInvitationDecision.ACCEPTED, AdultInvitationDecision.REJECTED,
    ])


def _enabled():
    # Hasta completar seguridad/API de M4.5, no publicar esta superficie por accidente.
    if not getattr(settings, "M45_ADULT_ADMIN_API_ENABLED", False):
        raise NotFound()


def _error(exc):
    # Nunca devolver el detalle interno de dominio ni datos de terceros.
    if isinstance(exc, (AdultAddContextError, AdultAddInvalidTargetError,
                        AdultAddDecisionDenied, AdultOperationReplayDeniedError)):
        raise PermissionDenied("La operación no está habilitada.") from exc
    if isinstance(exc, AdultOperationInvalidError):
        raise ValidationError({"detail": ["Parámetros administrativos inválidos."]}) from exc
    if isinstance(exc, (AdultAddError, AdultAddDecisionError, AdultOperationError)):
        raise ConflictError() from exc
    raise exc


def _result(request_id, replayed):
    obj = AdultContactRequest.objects.get(pk=request_id)
    return {"id": str(obj.pk), "status": obj.status,
            "operation": obj.operation, "replayed": replayed}


class AdultAdminBase(ContactsAPIView):
    permission_classes = (IsAuthenticated, IsActiveAccount, IsAdult)
    throttle_classes = (ContactsRateThrottle,)
    contact_rate_scope = "mutation"

    def initial(self, request, *args, **kwargs):
        # Inhabilitado incluso para usuarios anónimos, sin revelar rutas internas.
        _enabled()
        return super().initial(request, *args, **kwargs)


class AdultAddCreateView(AdultAdminBase):
    def post(self, request):
        serializer = AddInput(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            request_id, replayed = create_adult_contact_request(
                actor_id=request.user.pk, **serializer.validated_data
            )
        except (AdultAddError, AdultOperationError) as exc:
            _error(exc)
        return Response(_result(request_id, replayed),
                        status=status.HTTP_200_OK if replayed else status.HTTP_201_CREATED)


class AdultAddGuardianDecisionView(AdultAdminBase):
    contact_rate_scope = "decision"

    def post(self, request, request_id):
        serializer = GuardianDecisionInput(data=request.data)
        serializer.is_valid(raise_exception=True)
        obj = AdultContactRequest.objects.filter(
            pk=request_id, operation=AdultContactRequestOperation.ADD,
        ).only("id", "family_id", "child_id", "adult_id").first()
        if (obj is None or obj.family_id is None or not _current_family_scope(
            actor_id=request.user.pk, child_id=obj.child_id, family_id=obj.family_id,
        )):
            raise NotFound()
        try:
            result_id, replayed = decide_adult_contact_guardian(
                request_id=obj.pk, actor_id=request.user.pk,
                child_id=obj.child_id, adult_id=obj.adult_id,
                **serializer.validated_data,
            )
        except (AdultAddDecisionError, AdultOperationError) as exc:
            _error(exc)
        return Response(_result(result_id, replayed))


class AdultAddInvitationDecisionView(AdultAdminBase):
    contact_rate_scope = "decision"

    def post(self, request, request_id):
        serializer = InvitationDecisionInput(data=request.data)
        serializer.is_valid(raise_exception=True)
        obj = AdultContactRequest.objects.filter(
            pk=request_id, operation=AdultContactRequestOperation.ADD,
            adult_id=request.user.pk,
        ).only("id", "child_id", "adult_id").first()
        if obj is None:
            raise NotFound()
        try:
            result_id, replayed = decide_adult_contact_invitation(
                request_id=obj.pk, actor_id=request.user.pk,
                child_id=obj.child_id, adult_id=obj.adult_id,
                **serializer.validated_data,
            )
        except (AdultAddDecisionError, AdultOperationError) as exc:
            _error(exc)
        return Response(_result(result_id, replayed))
