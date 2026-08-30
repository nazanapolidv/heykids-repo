from rest_framework.permissions import BasePermission

from modules.accounts.models import UserType


class IsAdult(BasePermission):
    """
    Permite acceso únicamente a usuarios adultos autenticados.
    """

    message = "Esta operación requiere una cuenta adulta."

    def has_permission(self, request, view):
        user = request.user

        return bool(
            user
            and user.is_authenticated
            and user.user_type == UserType.ADULT
        )


class IsChild(BasePermission):
    """
    Permite acceso únicamente a usuarios infantiles autenticados.
    """

    message = "Esta operación requiere una cuenta infantil."

    def has_permission(self, request, view):
        user = request.user

        return bool(
            user
            and user.is_authenticated
            and user.user_type == UserType.CHILD
        )
