"""M4.5: ticket WS solo para adultos activos, conservando ruta M4 child-only."""
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import IsAuthenticated

from modules.accounts.models import UserType
from modules.contacts.permissions import IsActiveAccount
from modules.messaging.api.views import WSTicketView


class AdultWSTicketView(WSTicketView):
    permission_classes = (IsAuthenticated, IsActiveAccount)

    def post(self, request):
        if request.user.user_type != UserType.ADULT:
            raise PermissionDenied("Operación reservada a cuentas adultas.")
        return super().post(request)
