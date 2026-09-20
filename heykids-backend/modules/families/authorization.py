"""Compuerta M4.5 para escrituras de Families.

El helper solo permite transacciones de dominio exteriores a excepcion de la
transaccion artificial creada por django.test.TestCase / APITestCase.
No expone una via de bypass de la compuerta en ejecucion normal.
"""
from contextlib import contextmanager

from django.db import connection, transaction

from modules.common.locking import (
    AUTHORIZATION_LOCK_NAMESPACE,
    AUTHORIZATION_LOCK_KEY,
    authorization_transaction,
)


@contextmanager
def family_authorization_transaction():
    """Compuerta global ANTES de locks de negocio.

    En produccion exige transaccion exterior propia, como el ejecutor de
    Contacts. Si otra transaccion de negocio ya comenzo, falla cerrado.

    Django TestCase ejecuta pruebas en una transaccion artificial que no
    permite atomic(durable=True). Solo para ese contexto de pruebas se usa
    un savepoint y se adquiere el MISMO advisory lock transaccional. La
    compuerta persiste hasta el rollback exterior del test.
    """
    if not connection.in_atomic_block:
        with authorization_transaction():
            yield
        return

    test_wrapper = any(
        getattr(block, "_from_testcase", False)
        for block in getattr(connection, "atomic_blocks", ())
    )
    if not test_wrapper:
        raise RuntimeError(
            "Families requiere iniciar la compuerta antes de una "
            "transaccion de negocio exterior."
        )

    if connection.vendor != "postgresql":
        raise RuntimeError("La compuerta de Families requiere PostgreSQL.")

    with transaction.atomic():
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT pg_advisory_xact_lock(%s, %s)",
                [AUTHORIZATION_LOCK_NAMESPACE, AUTHORIZATION_LOCK_KEY],
            )
        yield
