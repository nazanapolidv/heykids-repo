"""Comando de ejecución controlada de la outbox M7."""

import logging

from django.core.management.base import (
    BaseCommand,
    CommandError,
)

from modules.alerts.delivery_processing_services import (
    get_due_alert_delivery_ids,
)
from modules.alerts.delivery_runner import (
    run_alert_delivery_batch,
)


logger = logging.getLogger(__name__)


class Command(BaseCommand):
    help = (
        "Inspecciona trabajos Alerts pendientes. "
        "Solo publica con --execute."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--execute",
            action="store_true",
            help="Procesa y publica trabajos elegibles.",
        )

        parser.add_argument(
            "--limit",
            type=int,
            default=50,
            help="Máximo de trabajos a inspeccionar o procesar (1-100).",
        )

    def handle(self, *args, **options):
        limit = options["limit"]

        if (
            not isinstance(limit, int)
            or isinstance(limit, bool)
            or not 1 <= limit <= 100
        ):
            raise CommandError(
                "--limit debe estar entre 1 y 100."
            )

        try:
            if not options["execute"]:
                due_ids = get_due_alert_delivery_ids(
                    limit=limit
                )

                self.stdout.write(
                    "DRY-RUN: "
                    f"candidatos_observados={len(due_ids)} "
                    f"limite={limit}. "
                    "Sin adquisición ni publicación."
                )
                return

            result = run_alert_delivery_batch(
                limit=limit
            )

        except Exception as exc:
            logger.error(
                "Procesamiento Alerts interrumpido. "
                "error_type=%s",
                type(exc).__name__,
            )
            raise CommandError(
                "No se pudo completar el procesamiento. "
                "Los trabajos no confirmados podrán "
                "recuperarse según su lease."
            ) from None

        self.stdout.write(
            "EXECUTED: "
            f"scanned={result.scanned} "
            f"claimed={result.claimed} "
            f"transport_accepted={result.transport_accepted} "
            f"transport_failed={result.transport_failed} "
            f"skipped={result.skipped} "
            f"completion_not_applied="
            f"{result.completion_not_applied}"
        )
