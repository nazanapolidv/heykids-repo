from datetime import datetime


class ChildAuthenticationError(Exception):
    """
    Error base para autenticación infantil.
    """


class InvalidChildCredentialsError(ChildAuthenticationError):
    """
    El alias o PIN proporcionado no permite autenticar al niño.
    """


class ChildCredentialLockedError(ChildAuthenticationError):
    """
    La credencial infantil se encuentra temporalmente bloqueada.
    """

    def __init__(self, locked_until: datetime):
        self.locked_until = locked_until
        super().__init__("La credencial infantil está temporalmente bloqueada.")

class ChildPinUnchangedError(Exception):
    """
    El nuevo PIN coincide con el PIN actual.
    """

    def __init__(self):
        super().__init__("El nuevo PIN debe ser diferente del PIN actual.")

class InvalidAdultCredentialsError(Exception):
    """
    El email o la contraseña no permiten autenticar al adulto.
    """