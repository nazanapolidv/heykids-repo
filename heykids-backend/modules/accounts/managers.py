from django.contrib.auth.base_user import BaseUserManager

from .validators import normalize_alias, validate_alias


class UserManager(BaseUserManager):
    """
    Manager del modelo User de HeyKids.

    Expone métodos explícitos para crear adultos y niños, evitando
    inferir el tipo de usuario a partir de email, password u otros datos.
    """

    use_in_migrations = True

    @staticmethod
    def _normalize_email(email: str) -> str:
        """
        Normaliza el email usado por cuentas adultas.

        HeyKids considera el email completo case-insensitive.
        """
        if not email:
            return ""

        return email.strip().lower()

    @staticmethod
    def _normalize_and_validate_alias(alias: str) -> str:
        """
        Normaliza y valida el alias antes de crear un usuario.
        """
        normalized_alias = normalize_alias(alias)
        validate_alias(normalized_alias)
        return normalized_alias

    def create_adult(
        self,
        *,
        email: str,
        alias: str,
        password: str,
        **extra_fields,
    ):
        """
        Crea una cuenta adulta.

        Reglas:
        - email obligatorio;
        - alias obligatorio y normalizado;
        - password obligatorio;
        - user_type siempre ADULT.
        """
        email = self._normalize_email(email)

        if not email:
            raise ValueError("Adult users require an email.")

        if not password:
            raise ValueError("Adult users require a password.")

        alias = self._normalize_and_validate_alias(alias)

        extra_fields["user_type"] = "ADULT"

        user = self.model(
            email=email,
            alias=alias,
            **extra_fields,
        )

        user.set_password(password)
        user.full_clean()
        user.save(using=self._db)

        return user

    def create_child(
        self,
        *,
        alias: str,
        **extra_fields,
    ):
        """
        Crea únicamente la identidad User de un niño.

        El registro infantil completo debe realizarse posteriormente
        desde una capa de services que cree también ChildProfile y
        ChildCredential dentro de una transacción.
        """
        alias = self._normalize_and_validate_alias(alias)

        extra_fields["user_type"] = "CHILD"

        user = self.model(
            email=None,
            alias=alias,
            **extra_fields,
        )

        user.set_unusable_password()
        user.full_clean()
        user.save(using=self._db)

        return user

    def create_user(
        self,
        *,
        user_type: str,
        alias: str,
        email: str | None = None,
        password: str | None = None,
        **extra_fields,
    ):
        """
        Método general requerido para creación programática.

        En código de dominio se prefieren create_adult() y
        create_child() por ser explícitos.
        """
        if user_type == "ADULT":
            return self.create_adult(
                email=email,
                alias=alias,
                password=password,
                **extra_fields,
            )

        if user_type == "CHILD":
            if email:
                raise ValueError("Child users cannot have an email.")

            if password:
                raise ValueError(
                    "Child users cannot use the standard password mechanism."
                )

            return self.create_child(
                alias=alias,
                **extra_fields,
            )

        raise ValueError("Invalid user type.")

    def create_superuser(
        self,
        email: str,
        alias: str,
        password: str | None = None,
        **extra_fields,
    ):
        """
        Crea un superusuario técnico de Django.

        Todo superusuario es tratado como una cuenta ADULT.
        """
        extra_fields.setdefault("is_staff", True)
        extra_fields.setdefault("is_superuser", True)
        extra_fields.setdefault("is_active", True)

        if extra_fields.get("is_staff") is not True:
            raise ValueError("Superuser must have is_staff=True.")

        if extra_fields.get("is_superuser") is not True:
            raise ValueError("Superuser must have is_superuser=True.")

        if extra_fields.get("is_active") is not True:
            raise ValueError("Superuser must have is_active=True.")

        return self.create_adult(
            email=email,
            alias=alias,
            password=password,
            **extra_fields,
        )
