import logging

from django.core.management.base import (
    BaseCommand,
    CommandError,
)

from modules.moderation.models import ModerationDecision
from modules.risk.exceptions import RiskDomainError
from modules.risk.services import process_moderation_decision


logger = logging.getLogger(__name__)


class Command(BaseCommand):
    help = (
        "Recupera ModerationDecision con señales que puedan "
        "requerir procesamiento Risk."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--limit",
            type=int,
            required=True,
            help=(
                "Cantidad máxima de decisiones candidatas "
                "a intentar."
            ),
        )

    def handle(self, *args, **options):
        limit = options["limit"]

        if limit <= 0:
            raise CommandError(
                "--limit debe ser mayor que cero."
            )

        candidates = list(
            ModerationDecision.objects
            .filter(
                signals__isnull=False,
            )
            .distinct()
            .order_by(
                "created_at",
                "id",
            )[:limit]
        )

        created = 0
        replays = 0
        failed = 0

        for decision in candidates:
            try:
                result = process_moderation_decision(
                    decision.pk
                )

            except RiskDomainError as exc:
                failed += 1

                logger.error(
                    "Falló recuperación Risk. "
                    "decision_id=%s error_type=%s",
                    decision.pk,
                    type(exc).__name__,
                )

                continue

            except Exception as exc:
                failed += 1

                # No incluir traceback ni el mensaje de la
                # excepción en logs operativos.
                logger.error(
                    "Falló inesperadamente recuperación Risk. "
                    "decision_id=%s error_type=%s",
                    decision.pk,
                    type(exc).__name__,
                )

                continue

            if result.created:
                created += 1
            else:
                replays += 1

        self.stdout.write(
            "candidatas={candidates} "
            "creadas={created} "
            "replays={replays} "
            "fallidas={failed}".format(
                candidates=len(candidates),
                created=created,
                replays=replays,
                failed=failed,
            )
        )
