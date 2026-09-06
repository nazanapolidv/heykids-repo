from rest_framework import status
from rest_framework.exceptions import APIException


class ConflictError(APIException):
    """
    Representa un conflicto entre una petición HTTP válida y el
    estado actual de un recurso del dominio Families.

    Ejemplos:
    - Family archivada.
    - Family con menores activos al intentar archivarla.
    - último adulto intentando abandonar la Family.
    - PRIMARY intentando abandonar sin transferir la tutela.
    - invitación ya resuelta.
    """

    status_code = status.HTTP_409_CONFLICT
    default_detail = "La operación entra en conflicto con el estado actual del recurso."
    default_code = "conflict"
