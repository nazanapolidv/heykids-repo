from django.conf import settings
from django.http import JsonResponse
from django.middleware.csrf import get_token
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_protect
from django.views.decorators.http import require_GET

from rest_framework import status
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.exceptions import InvalidToken

from modules.accounts.tokens import issue_auth_tokens
from modules.accounts.permissions import IsChild

from .serializers import (
    AdultLoginSerializer,
    AdultRegisterSerializer,
    ChildChangePinSerializer,
    ChildLoginSerializer,
    SessionLogoutSerializer,
    SessionRefreshSerializer,
    SessionUserSerializer,
)

from .exceptions import InvalidSessionError

@require_GET
def csrf_token_view(request):
    """
    Entrega un CSRF token para los flujos Web protegidos.
    """
    return JsonResponse(
        {
            "csrf_token": get_token(request),
        }
    )

def _set_refresh_cookie(response, refresh_token):
    """
    Configura la cookie HttpOnly utilizada para la sesión Web.
    """

    response.set_cookie(
        key=settings.AUTH_REFRESH_COOKIE_NAME,
        value=refresh_token,
        max_age=int(
            settings.SIMPLE_JWT[
                "REFRESH_TOKEN_LIFETIME"
            ].total_seconds()
        ),
        httponly=True,
        secure=settings.AUTH_REFRESH_COOKIE_SECURE,
        samesite=settings.AUTH_REFRESH_COOKIE_SAMESITE,
        path=settings.AUTH_REFRESH_COOKIE_PATH,
    )

def _delete_refresh_cookie(response):
    """
    Elimina la cookie HttpOnly utilizada para la sesión Web.
    """

    response.delete_cookie(
        key=settings.AUTH_REFRESH_COOKIE_NAME,
        path=settings.AUTH_REFRESH_COOKIE_PATH,
        samesite=settings.AUTH_REFRESH_COOKIE_SAMESITE,
    )

class SessionCurrentUserView(APIView):
    """
    Recupera la identidad mínima de la sesión autenticada.

    Válido para ADULT y CHILD.
    No expone credenciales ni tokens.
    """

    permission_classes = (IsAuthenticated,)

    def get(self, request):
        response = Response(
            SessionUserSerializer(request.user).data,
            status=status.HTTP_200_OK,
        )

        response["Cache-Control"] = (
            "private, no-store, max-age=0"
        )
        response["Pragma"] = "no-cache"

        return response


class AdultRegisterView(APIView):
    """
    Registra una nueva cuenta adulta.

    Este endpoint es público porque todavía no existe una sesión
    autenticada al momento del alta.
    """

    authentication_classes = ()
    permission_classes = (AllowAny,)

    def post(self, request):
        serializer = AdultRegisterSerializer(
            data=request.data,
        )

        serializer.is_valid(raise_exception=True)
        serializer.save()

        return Response(
            serializer.data,
            status=status.HTTP_201_CREATED,
        )

@method_decorator(csrf_protect, name="dispatch")
class AdultWebLoginView(APIView):
    """
    Autentica una cuenta adulta para el cliente Web.

    Access Token:
        se devuelve en el body.

    Refresh Token:
        se entrega exclusivamente mediante cookie HttpOnly.
    """

    authentication_classes = ()
    permission_classes = (AllowAny,)

    def post(self, request):
        serializer = AdultLoginSerializer(
            data=request.data,
        )

        serializer.is_valid(
            raise_exception=True
        )

        user = serializer.validated_data["user"]
        tokens = issue_auth_tokens(
            user=user
        )

        response = Response(
            {
                "access": tokens.access,
                "user": SessionUserSerializer(user).data,
            },
            status=status.HTTP_200_OK,
        )

        _set_refresh_cookie(
            response,
            tokens.refresh,
        )

        return response

class AdultMobileLoginView(APIView):
    """
    Autentica una cuenta adulta para el cliente Mobile.

    Access Token y Refresh Token se devuelven en el body.
    El cliente Mobile es responsable de persistir el refresh
    mediante almacenamiento seguro del sistema.
    """

    authentication_classes = ()
    permission_classes = (AllowAny,)

    def post(self, request):
        serializer = AdultLoginSerializer(
            data=request.data,
        )

        serializer.is_valid(raise_exception=True)

        user = serializer.validated_data["user"]
        tokens = issue_auth_tokens(user=user)

        return Response(
            {
                "access": tokens.access,
                "refresh": tokens.refresh,
                "user": SessionUserSerializer(user).data,
            },
            status=status.HTTP_200_OK,
        )

@method_decorator(csrf_protect, name="dispatch")
class SessionWebRefreshView(APIView):
    """
    Renueva una sesión Web utilizando el Refresh Token
    almacenado en una cookie HttpOnly.

    El refresh anterior se rota y queda invalidado.
    El nuevo Access Token se devuelve en el body y el
    nuevo Refresh Token reemplaza la cookie existente.
    """

    authentication_classes = ()
    permission_classes = (AllowAny,)

    def post(self, request):
        refresh_token = request.COOKIES.get(
            settings.AUTH_REFRESH_COOKIE_NAME
        )

        if not refresh_token:
            raise InvalidSessionError()

        serializer = SessionRefreshSerializer(
            data={
                "refresh": refresh_token,
            }
        )

        try:
            serializer.is_valid(
                raise_exception=True
            )
        except InvalidToken as exc:
            raise InvalidSessionError() from exc

        response = Response(
            {
                "access": serializer.validated_data[
                    "access_token"
                ],
            },
            status=status.HTTP_200_OK,
        )

        _set_refresh_cookie(
            response,
            serializer.validated_data[
                "refresh_token"
            ],
        )

        return response

class SessionMobileRefreshView(APIView):
    """
    Renueva una sesión Mobile.

    El Refresh Token llega en el body y, tras la rotación,
    se devuelve un nuevo Access Token y un nuevo Refresh Token.
    """

    authentication_classes = ()
    permission_classes = (AllowAny,)

    def post(self, request):
        serializer = SessionRefreshSerializer(
            data=request.data,
        )

        try:
            serializer.is_valid(
                raise_exception=True
            )
        except InvalidToken as exc:
            raise InvalidSessionError() from exc

        return Response(
            {
                "access": serializer.validated_data[
                    "access_token"
                ],
                "refresh": serializer.validated_data[
                    "refresh_token"
                ],
            },
            status=status.HTTP_200_OK,
        )

@method_decorator(csrf_protect, name="dispatch")
class SessionWebLogoutView(APIView):
    """
    Cierra una sesión Web.

    Si existe un Refresh Token válido, se agrega a la blacklist.
    La cookie se elimina siempre para que el logout sea idempotente.
    """

    authentication_classes = ()
    permission_classes = (AllowAny,)

    def post(self, request):
        refresh_token = request.COOKIES.get(
            settings.AUTH_REFRESH_COOKIE_NAME
        )

        if refresh_token:
            serializer = SessionLogoutSerializer(
                data={
                    "refresh": refresh_token,
                }
            )

            try:
                serializer.is_valid(
                    raise_exception=True
                )
            except InvalidToken:
                # Una sesión expirada, inválida o ya cerrada no
                # impide limpiar la cookie del navegador.
                pass

        response = Response(
            status=status.HTTP_204_NO_CONTENT,
        )

        _delete_refresh_cookie(response)

        return response

class SessionMobileLogoutView(APIView):
    """
    Cierra una sesión Mobile.

    Si el Refresh Token es válido, se agrega a la blacklist.
    Si ya está invalidado, expirado o en blacklist, el logout
    continúa siendo exitoso para mantener la operación idempotente.
    """

    authentication_classes = ()
    permission_classes = (AllowAny,)

    def post(self, request):
        serializer = SessionLogoutSerializer(
            data=request.data,
        )

        # Primero comprobamos la estructura del payload.
        if "refresh" not in request.data:
            serializer.is_valid(
                raise_exception=True
            )

        try:
            serializer.is_valid(
                raise_exception=True
            )
        except InvalidToken:
            # El objetivo del logout ya está cumplido si el
            # refresh no puede volver a utilizarse.
            pass

        return Response(
            status=status.HTTP_204_NO_CONTENT,
        )

@method_decorator(csrf_protect, name="dispatch")
class ChildWebLoginView(APIView):
    """
    Autentica una cuenta infantil para el cliente Web.

    Access Token:
        se devuelve en el body.

    Refresh Token:
        se entrega exclusivamente mediante cookie HttpOnly.
    """

    authentication_classes = ()
    permission_classes = (AllowAny,)

    def post(self, request):
        serializer = ChildLoginSerializer(
            data=request.data,
        )

        serializer.is_valid(
            raise_exception=True
        )

        user = serializer.validated_data["user"]

        tokens = issue_auth_tokens(
            user=user
        )

        response = Response(
            {
                "access": tokens.access,
                "user": SessionUserSerializer(user).data,
            },
            status=status.HTTP_200_OK,
        )

        _set_refresh_cookie(
            response,
            tokens.refresh,
        )

        return response

class ChildMobileLoginView(APIView):
    """
    Autentica una cuenta infantil para el cliente Mobile.

    Access Token y Refresh Token se devuelven en el body.
    """

    authentication_classes = ()
    permission_classes = (AllowAny,)

    def post(self, request):
        serializer = ChildLoginSerializer(
            data=request.data,
        )

        serializer.is_valid(
            raise_exception=True
        )

        user = serializer.validated_data["user"]

        tokens = issue_auth_tokens(
            user=user
        )

        return Response(
            {
                "access": tokens.access,
                "refresh": tokens.refresh,
                "user": SessionUserSerializer(user).data,
            },
            status=status.HTTP_200_OK,
        )

class ChildChangePinView(APIView):
    """
    Permite que un usuario infantil autenticado cambie su PIN.

    Requiere:
    - Access Token JWT válido.
    - Usuario autenticado.
    - Usuario de tipo CHILD.
    - PIN actual correcto.
    """

    permission_classes = (
        IsAuthenticated,
        IsChild,
    )

    def post(self, request):
        serializer = ChildChangePinSerializer(
            data=request.data,
            context={
                "child": request.user,
            },
        )

        serializer.is_valid(
            raise_exception=True
        )

        serializer.save()

        return Response(
            status=status.HTTP_204_NO_CONTENT,
        )