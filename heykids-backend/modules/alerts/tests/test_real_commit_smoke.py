"""Smoke M7 con commit real y datos sintéticos."""

import uuid
from datetime import timedelta
from io import StringIO
from unittest.mock import patch

from django.core.management import call_command
from django.test import TransactionTestCase

from modules.alerts.models import (
    Alert,
    AlertAudienceCapture,
    AlertEvidence,
    AlertRecipient,
)
from modules.messaging.crypto import EnvKeyProvider
from modules.messaging.services import send_message
from modules.messaging.tests.test_m5_child_child_moderation import (
    ChildChildModerationFixtureMixin,
)
from modules.moderation.models import ModerationDecision
from modules.risk.models import RiskAssessment


class AlertsRealCommitSmokeTests(
    ChildChildModerationFixtureMixin,
    TransactionTestCase,
):
    fixture_prefix = "m7.realcommit"

    def setUp(self):
        # TransactionTestCase no ejecuta automáticamente
        # setUpTestData como lo hace TestCase.
        self.setUpTestData()

    def test_priority_real_commit_and_reconciliation(self):
        identifier = uuid.uuid4()

        # El flujo real de Messaging ejecuta el callback
        # post-commit; solo se aísla el despacho realtime.
        with patch(
            "modules.messaging.services.dispatch_message_created"
        ):
            result = send_message(
                conversation_id=self.conversation.pk,
                sender=self.child_a,
                body="Me dijo: te voy a matar",
                client_message_id=identifier,
                key_provider=EnvKeyProvider(),
            )

        self.assertTrue(result.created)

        decision = ModerationDecision.objects.get(
            message=result.message
        )

        self.assertTrue(
            decision.signals.filter(
                protection_level="PRIORITY_SIGNAL"
            ).exists()
        )

        # Captura histórica de ambas familias.
        captures = {
            capture.subject_child_id: capture
            for capture in AlertAudienceCapture.objects.filter(
                moderation_decision=decision
            )
        }

        self.assertEqual(
            set(captures),
            {self.child_a.pk, self.child_b.pk},
        )

        expected_guardians_by_child = {
            self.child_a.pk: {
                self.primary_a.pk,
                self.secondary_a.pk,
            },
            self.child_b.pk: {
                self.primary_b.pk,
                self.secondary_b.pk,
            },
        }

        for child_id, capture in captures.items():
            self.assertIsNotNone(capture.completed_at)
            self.assertEqual(
                set(
                    capture.candidates.values_list(
                        "guardian_id",
                        flat=True,
                    )
                ),
                expected_guardians_by_child[child_id],
            )

        # Risk y Alerts deben haberse ejecutado tras el commit.
        self.assertTrue(
            RiskAssessment.objects.filter(
                trigger_decision=decision
            ).exists()
        )

        alerts = list(
            Alert.objects.filter(trigger_decision=decision)
        )

        self.assertTrue(alerts)

        for alert in alerts:
            self.assertTrue(
                AlertEvidence.objects.filter(
                    alert=alert,
                    moderation_signal__isnull=False,
                ).exists()
            )

            expected_guardians = set(
                captures[
                    alert.subject_child_id
                ].candidates.values_list(
                    "guardian_id", flat=True
                )
            )

            actual_guardians = set(
                AlertRecipient.objects.filter(
                    alert=alert
                ).values_list(
                    "recipient_id", flat=True
                )
            )

            # M7.2 selecciona automáticamente a los tutores
            # históricos que conservan autorización vigente.
            self.assertEqual(
                expected_guardians,
                expected_guardians_by_child[
                    alert.subject_child_id
                ],
            )
            self.assertEqual(
                actual_guardians,
                expected_guardians,
            )

            # Cada grant debe referenciar exactamente al
            # candidato de la captura histórica original.
            expected_candidates = set(
                captures[alert.subject_child_id]
                .candidates.values_list(
                    "guardian_id",
                    "pk",
                )
            )

            actual_grants = set(
                AlertRecipient.objects.filter(
                    alert=alert,
                    access_revoked_at__isnull=True,
                ).values_list(
                    "recipient_id",
                    "audience_candidate_id",
                )
            )

            self.assertEqual(
                actual_grants,
                expected_candidates,
            )

            self.assertFalse(
                AlertRecipient.objects.filter(
                    alert=alert,
                    access_revoked_at__isnull=False,
                ).exists()
            )

        # Estado antes de reconciliar.
        def counts():
            return (
                RiskAssessment.objects.count(),
                Alert.objects.count(),
                AlertEvidence.objects.count(),
                AlertRecipient.objects.count(),
                AlertAudienceCapture.objects.count(),
            )

        original_counts = counts()

        # Reconciliar dos veces la misma decisión.
        since = (
            decision.created_at - timedelta(minutes=1)
        ).isoformat()

        for _ in range(2):
            output = StringIO()

            call_command(
                "reconcile_alerts",
                batch_size=100,
                since=since,
                stdout=output,
            )

            self.assertIn("fallidas=0", output.getvalue())
            self.assertEqual(counts(), original_counts)
