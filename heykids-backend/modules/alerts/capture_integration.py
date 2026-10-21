"""Adaptador de aislamiento de fallos para la captura histórica de M7.

No se usa en replays ni en tareas posteriores al commit. No es la política
que concede o consulta permisos de alertas.
"""

import logging

from modules.alerts.capture_services import capture_audience_for_new_decision

logger = logging.getLogger(__name__)


def try_capture_audience_for_new_decision(*, decision_id) -> bool:
    """Captura en savepoint; un fallo deja la evidencia M5 intacta.

    Debe invocarse DENTRO de authorization_transaction() y solo cuando
    ModerationDecisionResult.created es True. Nunca reconstruir en replays.
    """
    try:
        capture_audience_for_new_decision(decision_id=decision_id)
    except Exception as exc:
        # Evitar traceback/mensajes potencialmente sensibles de excepciones.
        logger.error(
            "Falló captura histórica M7. decision_id=%s error_type=%s",
            decision_id,
            type(exc).__name__,
        )
        return False
    return True
