from dataclasses import dataclass

from rest_framework_simplejwt.tokens import RefreshToken

from .models import User


@dataclass(frozen=True)
class AuthTokens:
    """
    Par de tokens emitidos para una sesión autenticada.
    """

    access: str
    refresh: str


def issue_auth_tokens(*, user: User) -> AuthTokens:
    """
    Emite un Access Token y un Refresh Token para un usuario activo.

    Los tokens contienen únicamente la información de identidad mínima
    necesaria para autorización:
    - user_id: UUID del User;
    - user_type: ADULT o CHILD.

    PostgreSQL continúa siendo la fuente de verdad del resto de datos.
    """

    if not user.is_active:
        raise ValueError("Cannot issue tokens for an inactive user.")

    refresh = RefreshToken.for_user(user)

    refresh["user_type"] = user.user_type

    access = refresh.access_token

    return AuthTokens(
        access=str(access),
        refresh=str(refresh),
    )
