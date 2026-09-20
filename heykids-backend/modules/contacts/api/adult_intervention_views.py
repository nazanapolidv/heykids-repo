"""M4.5.18B: endpoints administrativos de suspensión, REVOKE y REACTIVATE.

Sin lógica de dominio duplicada. La autorización se vuelve a comprobar dentro
 de la compuerta transaccional por los servicios subyacentes.
"""

from rest_framework import serializers, status
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError
from rest_framework.response import Response

from modules.contacts.adult_add_services import _current_family_scope
from modules.contacts.adult_intervention_services import (
    AdultInterventionConflict,
    AdultInterventionDenied,
    AdultInterventionError,
    decide_adult_contact_intervention,
    request_adult_contact_reactivate,
    request_adult_contact_revoke,
    suspend_adult_contact,
)
from modules.contacts.adult_models import (
    AdultContactApprovalDecision,
    AdultContactRelationship,
    AdultContactRequest,
    AdultContactRequestOperation,
    AdultContactSuspension,
)
from modules.contacts.adult_operation_services import (
    AdultOperationError,
    AdultOperationInvalidError,
    AdultOperationReplayDeniedError,
)
from modules.contacts.api.adult_admin_views import AdultAdminBase, _result
from modules.contacts.api.exceptions import ConflictError
from modules.contacts.api.serializers import StrictInputSerializer


class InterventionInput(StrictInputSerializer):
    operation_id = serializers.UUIDField()


class InterventionDecisionInput(InterventionInput):
    decision = serializers.ChoiceField(choices=AdultContactApprovalDecision.choices)


def _visible_relationship(*, relationship_id, actor_id):
    """Evita revelar identificadores ajenos en la capa HTTP."""
    rel = AdultContactRelationship.objects.select_related(
        "source_request"
    ).filter(pk=relationship_id).first()
    if (
        rel is None
        or rel.source_request.family_id is None
        or not _current_family_scope(
            actor_id=actor_id,
            family_id=rel.source_request.family_id,
            child_id=rel.child_id,
        )
    ):
        raise NotFound()
    return rel


def _visible_request(*, request_id, actor_id):
    obj = AdultContactRequest.objects.select_related(
        "relationship__source_request"
    ).filter(
        pk=request_id,
        operation__in=[
            AdultContactRequestOperation.REVOKE,
            AdultContactRequestOperation.REACTIVATE,
        ],
        relationship__isnull=False,
    ).first()
    if obj is None:
        raise NotFound()
    rel = _visible_relationship(
        relationship_id=obj.relationship_id, actor_id=actor_id
    )
    if obj.family_id is None or obj.family_id != rel.source_request.family_id:
        raise NotFound()
    return obj


def _domain_error(exc):
    # Los fallos de autorización/operación no exponen datos de terceros.
    if isinstance(exc, (AdultInterventionDenied, AdultOperationReplayDeniedError)):
        raise PermissionDenied("La operación no está habilitada.") from exc
    if isinstance(exc, AdultOperationInvalidError):
        raise ValidationError({"detail": ["Parámetros administrativos inválidos."]}) from exc
    if isinstance(exc, (AdultInterventionConflict, AdultInterventionError, AdultOperationError)):
        raise ConflictError() from exc
    raise exc


class AdultContactInterventionCreateView(AdultAdminBase):
    """POST /adult/relationships/<uuid>/[suspend|revoke|reactivate]/"""

    def post(self, request, relationship_id, action):
        serializer = InterventionInput(data=request.data)
        serializer.is_valid(raise_exception=True)
        rel = _visible_relationship(
            relationship_id=relationship_id, actor_id=request.user.pk
        )
        service = {
            "suspend": suspend_adult_contact,
            "revoke": request_adult_contact_revoke,
            "reactivate": request_adult_contact_reactivate,
        }.get(action)
        if service is None:
            raise NotFound()
        try:
            result_id, replayed = service(
                operation_id=serializer.validated_data["operation_id"],
                relationship_id=rel.pk,
                actor_id=request.user.pk,
                child_id=rel.child_id,
                adult_id=rel.adult_id,
            )
        except (AdultInterventionError, AdultOperationError) as exc:
            _domain_error(exc)
        if action == "suspend":
            episode = AdultContactSuspension.objects.get(pk=result_id)
            payload = {
                "id": str(episode.pk),
                "relationship_id": str(rel.pk),
                "status": "SUSPENDED",
                "replayed": replayed,
            }
        else:
            payload = _result(result_id, replayed)
        return Response(
            payload,
            status=status.HTTP_200_OK if replayed else status.HTTP_201_CREATED,
        )


class AdultContactInterventionDecisionView(AdultAdminBase):
    contact_rate_scope = "decision"

    def post(self, request, request_id):
        serializer = InterventionDecisionInput(data=request.data)
        serializer.is_valid(raise_exception=True)
        obj = _visible_request(request_id=request_id, actor_id=request.user.pk)
        try:
            result_id, replayed = decide_adult_contact_intervention(
                operation_id=serializer.validated_data["operation_id"],
                request_id=obj.pk,
                actor_id=request.user.pk,
                child_id=obj.child_id,
                adult_id=obj.adult_id,
                decision=serializer.validated_data["decision"],
            )
        except (AdultInterventionError, AdultOperationError) as exc:
            _domain_error(exc)
        return Response(_result(result_id, replayed))
