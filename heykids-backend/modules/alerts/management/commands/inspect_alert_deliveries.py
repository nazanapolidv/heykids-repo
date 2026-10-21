"""M7: inspección operativa de la outbox, sin mutaciones."""

from datetime import timedelta

from django.core.management.base import BaseCommand, CommandError
from django.db.models import Count
from django.utils import timezone

from modules.alerts.models import (
    AlertDelivery,
    AlertDeliveryStatus,
)


class Command(BaseCommand):
    help = (
        "Muestra estadísticas agregadas de AlertDelivery. "
        "No reclama, modifica ni publica entregas."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--stale-minutes",
            type=int,
            default=5,
            help="Umbral de antigüedad en minutos (1-1440).",
        )

    def handle(self, *args, **options):
        stale_minutes = options["stale_minutes"]

        if (
            not isinstance(stale_minutes, int)
            or isinstance(stale_minutes, bool)
            or not 1 <= stale_minutes <= 1440
        ):
            raise CommandError(
                "--stale-minutes debe estar entre 1 y 1440."
            )

        now = timezone.now()
        threshold = now - timedelta(minutes=stale_minutes)

        counts = {
            status: 0
            for status in AlertDeliveryStatus.values
        }

        rows = (
            AlertDelivery.objects
            .order_by()
            .values("status")
            .annotate(total=Count("pk"))
        )

        for row in rows:
            counts[row["status"]] = row["total"]

        pending_stale = AlertDelivery.objects.filter(
            status=AlertDeliveryStatus.PENDING,
            created_at__lte=threshold,
        ).count()

        retry_overdue = AlertDelivery.objects.filter(
            status=AlertDeliveryStatus.RETRY,
            next_attempt_at__lte=threshold,
        ).count()

        leases_expired = AlertDelivery.objects.filter(
            status=AlertDeliveryStatus.PROCESSING,
            lease_until__lte=now,
        ).count()

        self.stdout.write(
            "ALERT_DELIVERIES "
            f"total={sum(counts.values())} "
            f"pending={counts[AlertDeliveryStatus.PENDING]} "
            f"retry={counts[AlertDeliveryStatus.RETRY]} "
            f"processing={counts[AlertDeliveryStatus.PROCESSING]} "
            "transport_accepted="
            f"{counts[AlertDeliveryStatus.TRANSPORT_ACCEPTED]} "
            f"exhausted={counts[AlertDeliveryStatus.EXHAUSTED]} "
            f"cancelled={counts[AlertDeliveryStatus.CANCELLED]}"
        )

        self.stdout.write(
            "HEALTH "
            f"stale_minutes={stale_minutes} "
            f"pending_stale={pending_stale} "
            f"retry_overdue={retry_overdue} "
            f"leases_expired={leases_expired}"
        )
