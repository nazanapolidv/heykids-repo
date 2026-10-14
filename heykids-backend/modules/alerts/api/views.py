"""API REST de alertas para tutores activos."""

from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.permissions import BasePermission, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from modules.accounts.models import UserType
from modules.alerts.read_services import (
    get_authorized_alert_summary,
    list_authorized_alert_summaries,
    mark_alert_read,
)
from modules.contacts.permissions import IsActiveAccount

from .serializers import (
    AlertListQuerySerializer,
    AlertSummarySerializer,
)


class IsAlertsAdult(BasePermission):
    """Los niños y adultos autorizados no tutores no heredan acceso."""

    def has_permission(self, request, view):
        user = request.user
        return bool(
            user
            and user.is_authenticated
            and user.user_type == UserType.ADULT
        )


class AlertsAPIView(APIView):
    permission_classes = (
        IsAuthenticated,
        IsActiveAccount,
        IsAlertsAdult,
    )

    def finalize_response(self, request, response, *args, **kwargs):
        response = super().finalize_response(
            request, response, *args, **kwargs
        )
        response["Cache-Control"] = "no-store, no-cache, max-age=0"
        response["Pragma"] = "no-cache"
        return response


def _serialize_or_404(summary):
    if summary is None:
        raise NotFound("Recurso no encontrado.")

    return AlertSummarySerializer(summary).data


class AlertListView(AlertsAPIView):
    def get(self, request):
        query = AlertListQuerySerializer(data=request.query_params)
        query.is_valid(raise_exception=True)

        summaries, next_offset = list_authorized_alert_summaries(
            guardian_id=request.user.pk,
            **query.validated_data,
        )

        return Response({
            "results": AlertSummarySerializer(
                summaries, many=True
            ).data,
            "next_offset": next_offset,
        })


class AlertDetailView(AlertsAPIView):
    def get(self, request, alert_id):
        summary = get_authorized_alert_summary(
            alert_id=alert_id,
            guardian_id=request.user.pk,
        )
        return Response(_serialize_or_404(summary))


class AlertMarkReadView(AlertsAPIView):
    def post(self, request, alert_id):
        if request.data:
            raise ValidationError({
                "non_field_errors": [
                    "Esta operación no admite parámetros."
                ]
            })

        summary = mark_alert_read(
            alert_id=alert_id,
            guardian_id=request.user.pk,
        )
        return Response(_serialize_or_404(summary))
