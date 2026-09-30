"""
Integración post-commit de productores internos con Risk.

Este módulo constituye un adaptador fino: recibe únicamente el
identificador durable de una ModerationDecision y delega todo el
procesamiento de dominio a process_moderation_decision().

Nunca debe transportar plaintext, Message, señales reconstruidas
ni decisiones de policy proporcionadas por el caller.
"""

import logging
from functools import partial

from django.db import transaction

from modules.risk.exceptions import RiskDomainError
from modules.risk.services import process_moderation_decision


logger = logging.getLogger(__name__)


def schedule_risk_after_commit(*, decision_id) -> None:
    """
    Registra el intento Risk para ejecutarse después del commit
    de la transacción Messaging/M5 que creó la Decision.
    """

    transaction.on_commit(
        partial(
            process_risk_after_commit,
            decision_id=decision_id,
        ),
        robust=True,
    )



def process_risk_after_commit(*, decision_id) -> bool:
    """
    Intenta procesar una ModerationDecision ya committed.

    El fallo de Risk no puede alterar ni aparentar que falló la
    operación Messaging/M5 previamente confirmada.

    Returns:
        True si Risk completó el procesamiento o resolvió un replay.
        False si el intento falló y debe quedar recuperable.
    """

    try:
        process_moderation_decision(decision_id)

    except RiskDomainError as exc:
        # No registrar mensajes, contenido, señales ni metadata
        # derivada del plaintext. decision_id y tipo de error son
        # suficientes para correlación operativa.
        logger.error(
            "Falló Risk post-commit. "
            "decision_id=%s error_type=%s",
            decision_id,
            type(exc).__name__,
        )
        return False

    except Exception as exc:
        # No incluir traceback ni el mensaje de la excepción:
        # una excepción inesperada se considera input no confiable
        # para logging y podría contener información sensible.
        logger.error(
            "Falló inesperadamente Risk post-commit. "
            "decision_id=%s error_type=%s",
            decision_id,
            type(exc).__name__,
        )
        return False

    return True
