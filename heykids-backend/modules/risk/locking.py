import hashlib
from collections.abc import Iterable
from contextlib import contextmanager
from uuid import UUID

from django.core.exceptions import ImproperlyConfigured
from django.db import connection, transaction

from modules.risk.exceptions import RiskValidationError


RISK_LOCK_NAMESPACE = 0x524B

_LOCK_DOMAIN = b"heykids:risk:subject-child:v1:"


def risk_lock_key(subject_child_id: UUID) -> int:
    """
    Deriva una clave PostgreSQL int32 estable para un subject_child.

    La clave sólo se utiliza para serialización. No constituye identidad
    de dominio y una eventual colisión únicamente agrega serialización.
    """

    if not isinstance(subject_child_id, UUID):
        raise RiskValidationError(
            "subject_child_id debe ser UUID."
        )

    digest = hashlib.sha256(
        _LOCK_DOMAIN + subject_child_id.bytes
    ).digest()

    return int.from_bytes(
        digest[:4],
        byteorder="big",
        signed=True,
    )


def ordered_subject_child_ids(
    subject_child_ids: Iterable[UUID],
) -> tuple[UUID, ...]:
    try:
        candidates = tuple(subject_child_ids)
    except TypeError as exc:
        raise RiskValidationError(
            "subject_child_ids debe ser iterable."
        ) from exc

    if not candidates:
        raise RiskValidationError(
            "subject_child_ids no puede estar vacío."
        )

    for subject_child_id in candidates:
        if not isinstance(subject_child_id, UUID):
            raise RiskValidationError(
                "subject_child_ids debe contener UUID."
            )

    return tuple(
        sorted(
            set(candidates),
            key=lambda value: value.int,
        )
    )


def _acquire_subject_locks(
    subject_child_ids: tuple[UUID, ...],
):
    if connection.vendor != "postgresql":
        raise ImproperlyConfigured(
            "La serialización de Risk requiere PostgreSQL."
        )

    with connection.cursor() as cursor:
        for subject_child_id in subject_child_ids:
            cursor.execute(
                "SELECT pg_advisory_xact_lock(%s, %s)",
                [
                    RISK_LOCK_NAMESPACE,
                    risk_lock_key(subject_child_id),
                ],
            )


@contextmanager
def risk_transaction(
    subject_child_ids: Iterable[UUID],
):
    """
    Abre la frontera transaccional propia de Risk y adquiere locks
    de subject_child en orden UUID ascendente.

    En ejecución normal exige ser la transacción exterior. Django
    TestCase crea una transacción artificial; únicamente en ese
    contexto se permite un savepoint para ejecutar pruebas.
    """

    ordered_ids = ordered_subject_child_ids(
        subject_child_ids
    )

    if connection.vendor != "postgresql":
        raise ImproperlyConfigured(
            "La serialización de Risk requiere PostgreSQL."
        )

    if not connection.in_atomic_block:
        with transaction.atomic(durable=True):
            _acquire_subject_locks(ordered_ids)
            yield
        return

    test_wrapper = any(
        getattr(block, "_from_testcase", False)
        for block in getattr(
            connection,
            "atomic_blocks",
            (),
        )
    )

    if not test_wrapper:
        raise RuntimeError(
            "Risk requiere iniciar su transacción antes de una "
            "transacción de negocio exterior."
        )

    with transaction.atomic():
        _acquire_subject_locks(ordered_ids)
        yield
