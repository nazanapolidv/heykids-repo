"""M7.4-3B2: recuperación durable mediante reconciliación."""

import uuid
from datetime import timedelta
from io import StringIO
from unittest.mock import patch

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase
from django.utils import timezone

from modules.alerts.models import Alert, AlertEvidence
from modules.messaging.crypto import EnvKeyProvider
from modules.messaging.services import send_message
from modules.messaging.tests.test_m5_child_adult_moderation import (
    ChildAdultModerationFixtureMixin,
)
from modules.messaging.tests.test_m5_child_child_moderation import (
    ChildChildModerationFixtureMixin,
)
from modules.moderation.models import ModerationDecision
from modules.risk.models import RiskAssessment
from modules.alerts.materialization_services import (
    materialize_alerts_for_decision,
)


PRIORITY_TEXT = "Me dijo: te voy a matar"


class ReconcileAlertsCommandTests(
    ChildChildModerationFixtureMixin,
    TestCase,
):
    fixture_prefix = "m7.3b2.cc"

    def setUp(self):
        self.provider = EnvKeyProvider()

    def _create_unprocessed_decision(self, *, body=PRIORITY_TEXT):
        # Simula pérdida del callback después de crear la
        # decisión, conservando sus datos durables.
        with self.captureOnCommitCallbacks(execute=False):
            result = send_message(
                conversation_id=self.conversation.pk,
                sender=self.child_a,
                body=body,
                client_message_id=uuid.uuid4(),
                key_provider=self.provider,
            )

        self.assertTrue(result.created)

        return ModerationDecision.objects.get(
            message=result.message,
        )

    def _reconcile(
        self,
        *,
        batch_size=1,
        since="2000-01-01T00:00:00+00:00",
    ):
        output = StringIO()

        call_command(
            "reconcile_alerts",
            batch_size=batch_size,
            since=since,
            stdout=output,
        )

        return output.getvalue()

    def test_recovers_priority_when_callback_was_lost(self):
        decision = self._create_unprocessed_decision()

        self.assertFalse(
            Alert.objects.filter(
                trigger_decision=decision,
            ).exists()
        )

        # Aislamos Risk para comprobar específicamente la
        # recuperación de evidencia prioritaria M5.
        with patch(
            "modules.alerts.integration.process_risk_after_commit",
            return_value=True,
        ) as risk:
            output = self._reconcile()

        risk.assert_called_once_with(
            decision_id=decision.pk,
        )

        self.assertTrue(
            Alert.objects.filter(
                trigger_decision=decision,
            ).exists()
        )

        self.assertTrue(
            AlertEvidence.objects.filter(
                alert__trigger_decision=decision,
                moderation_signal__isnull=False,
            ).exists()
        )

        self.assertIn("correctas=1", output)
        self.assertIn("fallidas=0", output)

    def test_second_reconciliation_does_not_duplicate(self):
        self._create_unprocessed_decision()

        with patch(
            "modules.alerts.integration.process_risk_after_commit",
            return_value=True,
        ):
            self._reconcile()

            alert_ids_before = set(
                Alert.objects.values_list("pk", flat=True)
            )
            evidence_ids_before = set(
                AlertEvidence.objects.values_list(
                    "pk", flat=True
                )
            )

            self.assertTrue(alert_ids_before)
            self.assertTrue(evidence_ids_before)

            self._reconcile()

        self.assertEqual(
            alert_ids_before,
            set(Alert.objects.values_list("pk", flat=True)),
        )
        self.assertEqual(
            evidence_ids_before,
            set(
                AlertEvidence.objects.values_list(
                    "pk", flat=True
                )
            ),
        )

    def test_decision_without_signals_is_not_selected(self):
        decision = self._create_unprocessed_decision(
            body="Hola",
        )

        self.assertFalse(decision.signals.exists())

        with patch(
            "modules.alerts.management.commands."
            "reconcile_alerts."
            "process_alerts_and_risk_after_commit"
        ) as processor:
            output = self._reconcile()

        processor.assert_not_called()
        self.assertIn("examinadas=0", output)

    def test_pagination_processes_all_candidates(self):
        decisions = [
            self._create_unprocessed_decision()
            for _ in range(3)
        ]

        expected_ids = list(
            ModerationDecision.objects
            .filter(signals__isnull=False)
            .distinct()
            .order_by("created_at", "pk")
            .values_list("pk", flat=True)
        )

        processed_ids = []

        def processor(*, decision_id):
            processed_ids.append(decision_id)
            return True

        with patch(
            "modules.alerts.management.commands."
            "reconcile_alerts."
            "process_alerts_and_risk_after_commit",
            side_effect=processor,
        ):
            output = self._reconcile(batch_size=1)

        self.assertEqual(len(decisions), 3)
        self.assertEqual(processed_ids, expected_ids)
        self.assertEqual(len(set(processed_ids)), 3)
        self.assertIn("examinadas=3", output)
        self.assertIn("correctas=3", output)

    def test_failure_does_not_stop_remaining_candidates(self):
        for _ in range(3):
            self._create_unprocessed_decision()

        processed_ids = []

        def processor(*, decision_id):
            processed_ids.append(decision_id)

            if len(processed_ids) == 1:
                raise RuntimeError(
                    "contenido sensible sintético"
                )

            return True

        output = StringIO()

        with patch(
            "modules.alerts.management.commands."
            "reconcile_alerts."
            "process_alerts_and_risk_after_commit",
            side_effect=processor,
        ), patch(
            "modules.alerts.management.commands."
            "reconcile_alerts.logger"
        ) as logger:
            with self.assertRaises(CommandError):
                call_command(
                    "reconcile_alerts",
                    batch_size=1,
                    since="2000-01-01T00:00:00+00:00",
                    stdout=output,
                )

        self.assertEqual(len(processed_ids), 3)
        self.assertIn("examinadas=3", output.getvalue())
        self.assertIn("correctas=2", output.getvalue())
        self.assertIn("fallidas=1", output.getvalue())

        logger.error.assert_called_once()
        self.assertNotIn(
            "contenido sensible sintético",
            str(logger.error.call_args),
        )

    def test_rejects_invalid_batch_size(self):
        with self.assertRaisesRegex(
            CommandError,
            "mayor que cero",
        ):
            self._reconcile(batch_size=0)


    def test_recovery_executes_real_risk(self):
        decision = self._create_unprocessed_decision()

        self.assertFalse(
            RiskAssessment.objects.filter(
                trigger_decision=decision
            ).exists()
        )

        output = self._reconcile(batch_size=1)

        assessments_before = set(
            RiskAssessment.objects.filter(
                trigger_decision=decision
            ).values_list("pk", flat=True)
        )

        alerts_before = set(
            Alert.objects.filter(
                trigger_decision=decision
            ).values_list("pk", flat=True)
        )

        evidence_before = set(
            AlertEvidence.objects.filter(
                alert__trigger_decision=decision
            ).values_list("pk", flat=True)
        )

        self.assertTrue(assessments_before)
        self.assertTrue(alerts_before)
        self.assertTrue(evidence_before)
        self.assertIn("correctas=1", output)

        self._reconcile(batch_size=1)

        self.assertEqual(
            assessments_before,
            set(
                RiskAssessment.objects.filter(
                    trigger_decision=decision
                ).values_list("pk", flat=True)
            ),
        )

        self.assertEqual(
            alerts_before,
            set(
                Alert.objects.filter(
                    trigger_decision=decision
                ).values_list("pk", flat=True)
            ),
        )

        self.assertEqual(
            evidence_before,
            set(
                AlertEvidence.objects.filter(
                    alert__trigger_decision=decision
                ).values_list("pk", flat=True)
            ),
        )

    def test_recovers_failure_after_risk_processing(self):
        decision = self._create_unprocessed_decision()

        calls = 0

        def fail_second_materialization(*, decision_id):
            nonlocal calls
            calls += 1

            if calls == 2:
                raise RuntimeError(
                    "fallo sintético posterior a Risk"
                )

            return materialize_alerts_for_decision(
                decision_id=decision_id
            )

        with patch(
            "modules.alerts.integration."
            "materialize_alerts_for_decision",
            side_effect=fail_second_materialization,
        ):
            with self.assertRaises(CommandError):
                self._reconcile(batch_size=1)

        self.assertEqual(calls, 2)

        self.assertTrue(
            RiskAssessment.objects.filter(
                trigger_decision=decision
            ).exists()
        )

        alerts_before = set(
            Alert.objects.filter(
                trigger_decision=decision
            ).values_list("pk", flat=True)
        )

        self.assertTrue(alerts_before)

        # Reintento completo después de una ejecución parcial.
        output = self._reconcile(batch_size=1)

        self.assertIn("fallidas=0", output)

        self.assertEqual(
            alerts_before,
            set(
                Alert.objects.filter(
                    trigger_decision=decision
                ).values_list("pk", flat=True)
            ),
        )

        evidence_after = set(
            AlertEvidence.objects.filter(
                alert__trigger_decision=decision
            ).values_list("pk", flat=True)
        )

        self.assertTrue(evidence_after)

        # Un nuevo barrido tampoco debe duplicar evidencias.
        self._reconcile(batch_size=1)

        self.assertEqual(
            evidence_after,
            set(
                AlertEvidence.objects.filter(
                    alert__trigger_decision=decision
                ).values_list("pk", flat=True)
            ),
        )


    def test_pagination_with_identical_timestamps(self):
        decisions = [
            self._create_unprocessed_decision()
            for _ in range(3)
        ]

        timestamp = timezone.now() - timedelta(minutes=2)

        ModerationDecision.objects.filter(
            pk__in=[decision.pk for decision in decisions]
        ).update(created_at=timestamp)

        expected_ids = list(
            ModerationDecision.objects.filter(
                pk__in=[decision.pk for decision in decisions]
            )
            .order_by("created_at", "pk")
            .values_list("pk", flat=True)
        )

        processed_ids = []

        def processor(*, decision_id):
            processed_ids.append(decision_id)
            return True

        with patch(
            "modules.alerts.management.commands."
            "reconcile_alerts."
            "process_alerts_and_risk_after_commit",
            side_effect=processor,
        ):
            output = self._reconcile(batch_size=1)

        self.assertEqual(processed_ids, expected_ids)
        self.assertEqual(len(set(processed_ids)), 3)
        self.assertIn("examinadas=3", output)

    def test_cutoff_excludes_future_decisions(self):
        eligible = self._create_unprocessed_decision()
        future = self._create_unprocessed_decision()

        ModerationDecision.objects.filter(
            pk=future.pk
        ).update(
            created_at=timezone.now() + timedelta(days=1)
        )

        processed_ids = []

        def processor(*, decision_id):
            processed_ids.append(decision_id)
            return True

        with patch(
            "modules.alerts.management.commands."
            "reconcile_alerts."
            "process_alerts_and_risk_after_commit",
            side_effect=processor,
        ):
            output = self._reconcile(batch_size=1)

        self.assertEqual(processed_ids, [eligible.pk])
        self.assertNotIn(future.pk, processed_ids)
        self.assertIn("examinadas=1", output)


    def test_since_excludes_legacy_and_includes_boundary(self):
        legacy = self._create_unprocessed_decision()
        boundary = self._create_unprocessed_decision()
        newer = self._create_unprocessed_decision()

        since = timezone.now() - timedelta(minutes=2)

        ModerationDecision.objects.filter(
            pk=legacy.pk
        ).update(
            created_at=since - timedelta(microseconds=1)
        )

        ModerationDecision.objects.filter(
            pk=boundary.pk
        ).update(created_at=since)

        ModerationDecision.objects.filter(
            pk=newer.pk
        ).update(
            created_at=since + timedelta(microseconds=1)
        )

        processed_ids = []

        def processor(*, decision_id):
            processed_ids.append(decision_id)
            return True

        with patch(
            "modules.alerts.management.commands."
            "reconcile_alerts."
            "process_alerts_and_risk_after_commit",
            side_effect=processor,
        ):
            output = self._reconcile(
                batch_size=1,
                since=since.isoformat(),
            )

        self.assertEqual(
            processed_ids,
            [boundary.pk, newer.pk],
        )
        self.assertNotIn(legacy.pk, processed_ids)
        self.assertIn("examinadas=2", output)
        self.assertIn("fallidas=0", output)

    def test_since_is_required(self):
        with self.assertRaises(CommandError):
            call_command(
                "reconcile_alerts",
                batch_size=1,
                stdout=StringIO(),
            )

    def test_since_rejects_invalid_or_naive_datetime(self):
        for value in (
            "fecha-invalida",
            "2026-10-12T18:02:03",
        ):
            with self.subTest(value=value):
                with self.assertRaisesRegex(
                    CommandError,
                    "zona horaria",
                ):
                    self._reconcile(since=value)


class ReconcileAlertsChildAdultTests(
    ChildAdultModerationFixtureMixin,
    TestCase,
):
    def setUp(self):
        self.create_fixture(prefix="m7.3b2.ca")
        self.double_guardianship()
        self.conversation = self.resolve_guardian_conversation()

    def test_recovers_child_adult_priority(self):
        with self.captureOnCommitCallbacks(execute=False):
            result = self.send(
                self.conversation,
                sender=self.child,
                body=PRIORITY_TEXT,
                client_message_id=uuid.uuid4(),
            )

        decision = ModerationDecision.objects.get(
            message=result.message
        )

        self.assertFalse(
            Alert.objects.filter(
                trigger_decision=decision
            ).exists()
        )

        output = StringIO()

        with patch(
            "modules.alerts.integration.process_risk_after_commit",
            return_value=True,
        ):
            call_command(
                "reconcile_alerts",
                batch_size=1,
                since="2000-01-01T00:00:00+00:00",
                stdout=output,
            )

        self.assertTrue(
            Alert.objects.filter(
                trigger_decision=decision,
                subject_child=self.child,
            ).exists()
        )

        self.assertTrue(
            AlertEvidence.objects.filter(
                alert__trigger_decision=decision,
                moderation_signal__isnull=False,
            ).exists()
        )

        self.assertIn("correctas=1", output.getvalue())
