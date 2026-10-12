"""M7.4-3B2: reconciliación durable de Alerts y Risk.

Recorre decisiones M5 confirmadas con señales, sin inferir
pendientes por ausencia de Alert o RiskAssessment.

No reconstruye capturas históricas ni concede permisos.
"""

import logging

from django.core.management.base import BaseCommand, CommandError
from django.db.models import Q
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from modules.alerts.integration import (
    process_alerts_and_risk_after_commit,
)
from modules.moderation.models import ModerationDecision


logger = logging.getLogger(__name__)


class Command(BaseCommand):
    help = (
        "Reconcilia decisiones M5 durables con Risk y Alerts "
        "mediante procesamiento idempotente."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--batch-size",
            type=int,
            default=100,
            help="Cantidad de decisiones por página.",
        )

        parser.add_argument(
            "--since",
            type=str,
            required=True,
            help=(
                "Inicio inclusivo en formato ISO 8601 "
                "con zona horaria."
            ),
        )

    def handle(self, *args, **options):
        batch_size = options["batch_size"]

        if batch_size <= 0:
            raise CommandError(
                "--batch-size debe ser mayor que cero."
            )

        raw_since = options["since"]

        try:
            since = parse_datetime(raw_since)
        except (TypeError, ValueError):
            since = None

        if since is None or timezone.is_naive(since):
            raise CommandError(
                "--since debe ser una fecha ISO 8601 "
                "válida con zona horaria."
            )

        cutoff = timezone.now()
        cursor = None

        processed = 0
        succeeded = 0
        failed = 0

        while True:
            queryset = (
                ModerationDecision.objects
                .filter(
                    signals__isnull=False,
                    created_at__gte=since,
                    created_at__lte=cutoff,
                )
                .distinct()
            )

            if cursor is not None:
                last_created_at, last_id = cursor

                queryset = queryset.filter(
                    Q(created_at__gt=last_created_at)
                    | Q(
                        created_at=last_created_at,
                        pk__gt=last_id,
                    )
                )

            batch = list(
                queryset
                .order_by("created_at", "pk")
                .values_list("created_at", "pk")[:batch_size]
            )

            if not batch:
                break

            for created_at, decision_id in batch:
                processed += 1

                try:
                    result = (
                        process_alerts_and_risk_after_commit(
                            decision_id=decision_id,
                        )
                    )
                except Exception as exc:
                    logger.error(
                        "Falló reconciliación M7. "
                        "decision_id=%s error_type=%s",
                        decision_id,
                        type(exc).__name__,
                    )
                    result = False

                if result:
                    succeeded += 1
                else:
                    failed += 1

            cursor = batch[-1]

        self.stdout.write(
            "examinadas={processed} "
            "correctas={succeeded} "
            "fallidas={failed}".format(
                processed=processed,
                succeeded=succeeded,
                failed=failed,
            )
        )

        if failed:
            raise CommandError(
                "Reconciliación incompleta: "
                f"{failed} decisiones fallidas."
            )
