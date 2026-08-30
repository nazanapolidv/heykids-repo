from rest_framework import status
from rest_framework.exceptions import APIException


class InvalidSessionError(APIException):
    """
    Indica que la sesión no puede renovarse porque el
    Refresh Token está ausente, expirado, invalidado o en blacklist.
    """

    status_code = status.HTTP_401_UNAUTHORIZED
    default_detail = "Sesión inválida o expirada."
    default_code = "invalid_session"
