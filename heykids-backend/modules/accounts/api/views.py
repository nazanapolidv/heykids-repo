from django.conf import settings
from rest_framework import status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from modules.accounts.tokens import issue_auth_tokens

from .serializers import (
    AdultLoginSerializer,
    AdultRegisterSerializer,
    SessionUserSerializer,
)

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

        serializer.is_valid(raise_exception=True)

        user = serializer.validated_data["user"]
        tokens = issue_auth_tokens(user=user)

        response = Response(
            {
                "access": tokens.access,
                "user": SessionUserSerializer(user).data,
            },
            status=status.HTTP_200_OK,
        )

        response.set_cookie(
            key=settings.AUTH_REFRESH_COOKIE_NAME,
            value=tokens.refresh,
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
