from rest_framework.permissions import BasePermission

from modules.accounts.models import User


class IsActiveAccount(BasePermission):
    """
    Exige una identidad autenticada que continúe activa en la DB.

    Los permisos de rol de Accounts se aplican adicionalmente
    en cada endpoint.
    """

    message = "La cuenta no está habilitada para esta operación."

    def has_permission(self, request, view):
        user = request.user

        if (
            user is None
            or not user.is_authenticated
            or user.pk is None
        ):
            return False

        return User.objects.filter(
            pk=user.pk,
            is_active=True,
        ).exists()
