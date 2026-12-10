"""Regression tests for PGQA-INC-003."""

import re
import uuid

from unittest.mock import patch

from django.db import connection
from django.test import TransactionTestCase

from modules.messaging.crypto import EnvKeyProvider
from modules.messaging.services import send_message

from modules.messaging.tests.test_m5_child_child_moderation import (
    ChildChildModerationFixtureMixin,
)

from modules.moderation.models import ModerationDecision
from modules.risk.models import RiskAssessment, RiskEvidence
from modules.risk.services import process_moderation_decision


class RiskRowLockScopeTests(
    ChildChildModerationFixtureMixin,
    TransactionTestCase,
):

    fixture_prefix = "risk.lockscope"

    def setUp(self):
        self.setUpTestData()

    def test_risk_row_locks_are_scoped_to_primary_models(self):

        targets = set()

        def verify(execute, sql, params, many, context):

            statement = str(sql)

            match = re.search(
                r'\bFROM\s+"(risk_riskevidence|risk_riskassessment)"',
                statement,
                re.IGNORECASE,
            )

            if match and re.search(
                r"\bFOR\s+UPDATE\b",
                statement,
                re.IGNORECASE,
            ):

                table = match.group(1)

                self.assertRegex(
                    statement,
                    r'\bFOR\s+UPDATE\s+OF\s+"?'
                    + re.escape(table)
                    + r'"?\s*$',
                )

                targets.add(table)

            return execute(sql, params, many, context)

        with connection.execute_wrapper(verify):

            with patch(
                "modules.messaging.services.dispatch_message_created"
            ):

                result = send_message(
                    conversation_id=self.conversation.pk,
                    sender=self.child_a,
                    body="Me dijo: te voy a matar",
                    client_message_id=uuid.uuid4(),
                    key_provider=EnvKeyProvider(),
                )

            decision = ModerationDecision.objects.get(
                message=result.message
            )

            assessments = RiskAssessment.objects.filter(
                trigger_decision=decision
            )

            self.assertTrue(assessments.exists())

            before = (
                RiskAssessment.objects.count(),
                RiskEvidence.objects.count(),
            )

            process_moderation_decision(decision.pk)

            self.assertEqual(
                before,
                (
                    RiskAssessment.objects.count(),
                    RiskEvidence.objects.count(),
                ),
            )

        self.assertEqual(
            targets,
            {
                "risk_riskevidence",
                "risk_riskassessment",
            },
        )
