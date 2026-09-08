"""
Primitivas compartidas de serialización transaccional.

La compuerta de autorización debe adquirirse antes de cualquier
otro lock de negocio. Todas las rutas que modifican o consumen
autorización deben respetar este contrato.
"""

from contextlib import contextmanager

from django.core.exceptions import ImproperlyConfigured
from django.db import connection, transaction


AUTHORIZATION_LOCK_NAMESPACE = 0x484B
AUTHORIZATION_LOCK_KEY = 1


@contextmanager
def authorization_transaction():
    """
    Abre una transacción exterior y adquiere la compuerta global
    de autorización de HeyKids.

    No puede utilizarse dentro de una transacción existente.
    PostgreSQL libera el advisory lock al hacer COMMIT o ROLLBACK.

    Los servicios internos pueden utilizar transaction.atomic()
    anidados, siempre que la compuerta ya haya sido adquirida.
    """

    if connection.vendor != "postgresql":
        raise ImproperlyConfigured(
            "La serialización de autorización requiere PostgreSQL."
        )

    with transaction.atomic(durable=True):
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT pg_advisory_xact_lock(%s, %s)",
                [
                    AUTHORIZATION_LOCK_NAMESPACE,
                    AUTHORIZATION_LOCK_KEY,
                ],
            )

        yield