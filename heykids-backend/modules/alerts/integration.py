"""M7.4-3B1: orquestación post-commit de Alerts (M5/M6) y Risk.

No lee plaintext, no reconstruye capturas históricas ni concede permisos.
Mantiene un único callback por ModerationDecision nueva.
"""

import logging
from functools import partial

from django.db import transaction

from modules.alerts.materialization_services import materialize_alerts_for_decision
from modules.risk.integration import process_risk_after_commit

logger = logging.getLogger(__name__)


def schedule_alerts_and_risk_after_commit(*, decision_id) -> None:
    """Programa el pipeline sobre datos committed, sin duplicar callbacks."""
    transaction.on_commit(
        partial(process_alerts_and_risk_after_commit, decision_id=decision_id),
        robust=True,
    )


def _try_materialize(*, decision_id, phase: str) -> bool:
    try:
        materialize_alerts_for_decision(decision_id=decision_id)
    except Exception as exc:
        # No incluir exception message ni traceback: podrían filtrar metadatos.
        logger.error(
            "Falló materialización M7 post-commit. "
            "decision_id=%s phase=%s error_type=%s",
            decision_id,
            phase,
            type(exc).__name__,
        )
        return False
    return True


def process_alerts_and_risk_after_commit(*, decision_id) -> bool:
    """Materializa M5, ejecuta Risk y complementa con M6, por separado.

    Los fallos de una etapa no impiden intentar las restantes; no se
    propagan al envío ya confirmado. ``False`` exige recuperación durable.
    Cada ejecución es idempotente gracias al servicio de M7.4-3A.
    """
    m5_ok = _try_materialize(decision_id=decision_id, phase="M5")

    try:
        risk_ok = process_risk_after_commit(decision_id=decision_id)
    except Exception as exc:
        # Defensa adicional ante errores inesperados en un adaptador externo.
        logger.error(
            "Falló adaptador Risk invocado por M7. "
            "decision_id=%s error_type=%s",
            decision_id,
            type(exc).__name__,
        )
        risk_ok = False

    m6_ok = _try_materialize(decision_id=decision_id, phase="M6")
    return bool(m5_ok and risk_ok and m6_ok)
