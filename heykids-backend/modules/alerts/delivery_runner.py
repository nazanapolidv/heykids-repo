"""M7.4-E: ejecución de un lote de entregas de Alerts.

PostgreSQL es la fuente de verdad.
La publicación ocurre fuera de authorization_transaction().
"""

import logging
from dataclasses import dataclass

from modules.alerts.delivery_processing_services import (
    claim_alert_delivery,
    complete_alert_delivery_attempt,
    get_due_alert_delivery_ids,
)
from modules.alerts.models import AlertDeliveryErrorCode
from modules.alerts.realtime import publish_alert_refresh


logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class AlertDeliveryBatchResult:
    scanned: int
    claimed: int
    transport_accepted: int
    transport_failed: int
    skipped: int
    completion_not_applied: int


def run_alert_delivery_batch(*, limit=50):
    """Procesa una cantidad acotada de trabajos elegibles.

    La autorización y los leases se revalidan en los servicios
    transaccionales. Los fallos de BD se propagan para permitir
    que el proceso termine con error y recupere leases luego.

    transport_accepted indica aceptación por Channels, nunca
    recepción efectiva por el cliente.
    """

    due_ids = get_due_alert_delivery_ids(limit=limit)

    claimed = 0
    accepted = 0
    failed = 0
    skipped = 0
    unconfirmed = 0

    for delivery_id in due_ids:
        claim = claim_alert_delivery(
            delivery_id=delivery_id
        )

        if claim is None:
            skipped += 1
            continue

        claimed += 1

        # No hay transacción de autorización abierta aquí.
        try:
            publication_ok = publish_alert_refresh(
                delivery_id=claim.delivery_id,
                recipient_id=claim.recipient_id,
            )
        except Exception as exc:
            # Nunca registrar exception message o traceback:
            # pueden contener datos privados.
            logger.error(
                "Fallo inesperado publicando Alerts. "
                "error_type=%s",
                type(exc).__name__,
            )
            publication_ok = False

        if not isinstance(publication_ok, bool):
            logger.error(
                "Publicador Alerts devolvió resultado inválido."
            )
            publication_ok = False

        # Un error en PostgreSQL NO debe ocultarse: el lease
        # vencerá y podrá recuperarse en otra ejecución.
        completed = complete_alert_delivery_attempt(
            delivery_id=claim.delivery_id,
            lease_token=claim.lease_token,
            transport_accepted=publication_ok,
            error_code=(
                None
                if publication_ok
                else AlertDeliveryErrorCode.TRANSPORT_FAILED
            ),
        )

        if not completed:
            # Otro worker pudo recuperar el lease, vencerlo
            # o la autorización pudo quedar revocada.
            unconfirmed += 1
        elif publication_ok:
            accepted += 1
        else:
            failed += 1

    return AlertDeliveryBatchResult(
        scanned=len(due_ids),
        claimed=claimed,
        transport_accepted=accepted,
        transport_failed=failed,
        skipped=skipped,
        completion_not_applied=unconfirmed,
    )
