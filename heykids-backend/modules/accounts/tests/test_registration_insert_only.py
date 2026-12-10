from datetime import date

from django.db import connection
from django.test import TestCase

from modules.accounts.models import (
    ChildCredential,
    ChildProfile,
)
from modules.accounts.services import register_child


class ChildRegistrationInsertOnlyTests(TestCase):
    """
    Regresión PGQA-INC-001.

    El registro infantil debe crear el perfil y la
    credencial mediante INSERT, sin intentar UPDATE
    sobre registros inexistentes.

    Esto permite ejecutar el servicio con privilegios
    restringidos de PostgreSQL.
    """

    def test_child_registration_uses_insert_only(self):
        operations = []

        tables = (
            "accounts_childprofile",
            "accounts_childcredential",
        )

        def observe(execute, sql, params, many, context):
            normalized = sql.strip().upper()
            operation = normalized.split(None, 1)[0]

            for table in tables:
                if (
                    f'"{table.upper()}"' in normalized
                    and operation in ("INSERT", "UPDATE")
                ):
                    operations.append((table, operation))

            return execute(sql, params, many, context)

        with connection.execute_wrapper(observe):
            child = register_child(
                alias="pgqaregression",
                birth_date=date(
                    date.today().year - 7, 1, 1
                ),
                pin="618392",
            )

        self.assertTrue(
            ChildProfile.objects.filter(
                user_id=child.pk
            ).exists()
        )

        self.assertTrue(
            ChildCredential.objects.filter(
                user_id=child.pk
            ).exists()
        )

        self.assertCountEqual(
            operations,
            [
                ("accounts_childprofile", "INSERT"),
                ("accounts_childcredential", "INSERT"),
            ],
        )
