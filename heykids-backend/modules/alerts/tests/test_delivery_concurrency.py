"""M7.4-G: concurrencia real entre workers de Alerts.

TransactionTestCase permite conexiones PostgreSQL independientes.
La compuerta global de autorización serializa las transiciones.
"""

import uuid
from concurrent.futures import (
    ThreadPoolExecutor,
    TimeoutError as FutureTimeout,
)
from datetime import timedelta
from threading import Barrier, Event, Lock
from unittest.mock import patch

from django.db import connections
from django.test import TransactionTestCase
from django.utils import timezone

from modules.alerts.delivery_processing_services import (
    claim_alert_delivery,
    complete_alert_delivery_attempt,
)
from modules.alerts.delivery_runner import (
    run_alert_delivery_batch,
)
from modules.alerts.materialization_services import (
    materialize_alerts_for_decision,
)
from modules.alerts.models import (
    Alert,
    AlertDelivery,
    AlertDeliveryStatus,
)
from modules.alerts.recipient_services import (
    select_alert_recipients,
)
from modules.families.authorization import (
    family_authorization_transaction,
)
from modules.families.models import (
    Family,
    GuardianRelationship,
    RelationshipStatus,
)
from modules.messaging.tests.test_m5_child_adult_moderation import (
    ChildAdultModerationFixtureMixin,
)
from modules.moderation.models import ModerationDecision


PRIORITY_TEXT = "Me dijo: te voy a matar"


class AlertDeliveryConcurrencyTests(
    ChildAdultModerationFixtureMixin,
    TransactionTestCase,
):
    def setUp(self):
        self.create_fixture(
            prefix=f"m7.dgc.{uuid.uuid4().hex[:8]}"
        )
        self.double_guardianship()

        conversation = self.resolve_guardian_conversation()

        sent = self.send(
            conversation,
            sender=self.child,
            body=PRIORITY_TEXT,
            client_message_id=uuid.uuid4(),
        )

        decision = ModerationDecision.objects.get(
            message=sent.message,
        )

        materialize_alerts_for_decision(
            decision_id=decision.pk,
        )

        self.alert = Alert.objects.get(
            trigger_decision=decision,
            subject_child=self.child,
        )

        select_alert_recipients(
            alert_id=self.alert.pk,
        )

        # Elegimos al tutor adicional para poder probar
        # su revocación sin alterar al tutor contraparte.
        self.delivery = (
            AlertDelivery.objects
            .select_related(
                "recipient_grant__audience_candidate__capture"
            )
            .filter(recipient_grant__alert=self.alert)
            .exclude(
                recipient_grant__recipient_id=conversation.adult_id
            )
            .get()
        )

        self.assertEqual(
            self.delivery.status,
            AlertDeliveryStatus.PENDING,
        )

    def test_two_workers_cannot_claim_same_delivery(self):
        barrier = Barrier(2)

        def worker():
            try:
                barrier.wait(timeout=10)

                return claim_alert_delivery(
                    delivery_id=self.delivery.pk,
                )
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [
                pool.submit(worker)
                for _ in range(2)
            ]

            results = [
                future.result(timeout=20)
                for future in futures
            ]

        claims = [
            result
            for result in results
            if result is not None
        ]

        self.assertEqual(len(claims), 1)
        self.assertEqual(claims[0].attempt_count, 1)

        self.delivery.refresh_from_db()

        self.assertEqual(
            self.delivery.status,
            AlertDeliveryStatus.PROCESSING,
        )
        self.assertEqual(self.delivery.attempt_count, 1)
        self.assertEqual(
            self.delivery.lease_token,
            claims[0].lease_token,
        )

    def test_two_batches_publish_same_delivery_only_once(self):
        barrier = Barrier(2)
        publication_lock = Lock()
        publications = []

        def synchronized_scan(*, limit):
            barrier.wait(timeout=10)
            return (self.delivery.pk,)

        def fake_publish(*, delivery_id, recipient_id):
            with publication_lock:
                publications.append(
                    (delivery_id, recipient_id)
                )
            return True

        def worker():
            try:
                return run_alert_delivery_batch(limit=1)
            finally:
                connections.close_all()

        with patch(
            "modules.alerts.delivery_runner."
            "get_due_alert_delivery_ids",
            side_effect=synchronized_scan,
        ), patch(
            "modules.alerts.delivery_runner."
            "publish_alert_refresh",
            side_effect=fake_publish,
        ):
            with ThreadPoolExecutor(max_workers=2) as pool:
                futures = [
                    pool.submit(worker)
                    for _ in range(2)
                ]

                results = [
                    future.result(timeout=20)
                    for future in futures
                ]

        self.assertEqual(
            sum(item.claimed for item in results),
            1,
        )
        self.assertEqual(
            sum(item.skipped for item in results),
            1,
        )
        self.assertEqual(
            sum(item.transport_accepted for item in results),
            1,
        )
        self.assertEqual(len(publications), 1)

        self.delivery.refresh_from_db()

        self.assertEqual(
            self.delivery.status,
            AlertDeliveryStatus.TRANSPORT_ACCEPTED,
        )
        self.assertEqual(self.delivery.attempt_count, 1)

    def test_recovered_lease_rejects_stale_worker(self):
        original = claim_alert_delivery(
            delivery_id=self.delivery.pk,
        )

        self.assertIsNotNone(original)

        # Simular que el primer worker excedió su lease.
        AlertDelivery.objects.filter(
            pk=self.delivery.pk,
        ).update(
            lease_until=(
                timezone.now() - timedelta(seconds=1)
            )
        )

        recovered = Event()

        def recovery_worker():
            try:
                claim = claim_alert_delivery(
                    delivery_id=self.delivery.pk,
                )
                return claim
            finally:
                recovered.set()
                connections.close_all()

        def stale_worker():
            try:
                if not recovered.wait(timeout=10):
                    raise AssertionError(
                        "No terminó la recuperación del lease."
                    )

                return complete_alert_delivery_attempt(
                    delivery_id=original.delivery_id,
                    lease_token=original.lease_token,
                    transport_accepted=True,
                )
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            recovery_future = pool.submit(recovery_worker)
            stale_future = pool.submit(stale_worker)

            replacement = recovery_future.result(timeout=20)
            stale_completed = stale_future.result(timeout=20)

        self.assertIsNotNone(replacement)
        self.assertEqual(replacement.attempt_count, 2)
        self.assertNotEqual(
            original.lease_token,
            replacement.lease_token,
        )
        self.assertFalse(stale_completed)

        self.assertTrue(
            complete_alert_delivery_attempt(
                delivery_id=replacement.delivery_id,
                lease_token=replacement.lease_token,
                transport_accepted=True,
            )
        )

        self.delivery.refresh_from_db()

        self.assertEqual(
            self.delivery.status,
            AlertDeliveryStatus.TRANSPORT_ACCEPTED,
        )
        self.assertEqual(self.delivery.attempt_count, 2)

    def test_committed_revocation_prevents_claim(self):
        candidate = (
            self.delivery.recipient_grant.audience_candidate
        )

        family_id = candidate.capture.family_id
        relationship_id = candidate.guardian_relationship_id
        guardian_id = self.delivery.recipient_grant.recipient_id

        started = Event()

        def worker():
            try:
                started.set()

                return claim_alert_delivery(
                    delivery_id=self.delivery.pk,
                )
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=1) as pool:
            with family_authorization_transaction():
                Family.objects.select_for_update().get(
                    pk=family_id,
                )

                updated = GuardianRelationship.objects.filter(
                    pk=relationship_id,
                    status=RelationshipStatus.ACTIVE,
                ).update(
                    status=RelationshipStatus.REVOKED,
                    revoked_at=timezone.now(),
                    revoked_by_id=guardian_id,
                )

                self.assertEqual(updated, 1)

                future = pool.submit(worker)

                self.assertTrue(
                    started.wait(timeout=5),
                    "El worker no comenzó.",
                )

                # Mientras Families conserva la compuerta,
                # Alerts no puede finalizar la adquisición.
                with self.assertRaises(FutureTimeout):
                    future.result(timeout=0.3)

            # La revocación ya fue confirmada.
            claim = future.result(timeout=20)

        self.assertIsNone(claim)

        self.delivery.refresh_from_db()

        self.assertEqual(
            self.delivery.status,
            AlertDeliveryStatus.CANCELLED,
        )
        self.assertEqual(self.delivery.attempt_count, 0)
        self.assertIsNone(self.delivery.lease_token)
        self.assertIsNone(self.delivery.lease_until)
        self.assertIsNone(self.delivery.next_attempt_at)
