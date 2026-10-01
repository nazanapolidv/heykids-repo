import uuid
from unittest.mock import patch

from django.test import SimpleTestCase

from modules.risk.exceptions import RiskStateError
from modules.risk.integration import (
    process_risk_after_commit,
    schedule_risk_after_commit,
)


class RiskPostCommitIntegrationTests(SimpleTestCase):
    @patch(
        "modules.risk.integration.transaction.on_commit"
    )
    @patch(
        "modules.risk.integration."
        "process_risk_after_commit"
    )
    def test_scheduler_registers_robust_post_commit_callback(
        self,
        processor,
        on_commit,
    ):
        decision_id = uuid.uuid4()

        schedule_risk_after_commit(
            decision_id=decision_id
        )

        on_commit.assert_called_once()

        callback = on_commit.call_args.args[0]

        self.assertTrue(
            on_commit.call_args.kwargs["robust"]
        )

        callback()

        processor.assert_called_once_with(
            decision_id=decision_id
        )


    @patch(
        "modules.risk.integration."
        "process_moderation_decision"
    )
    def test_success_returns_true_and_processes_decision_id(
        self,
        processor,
    ):
        decision_id = uuid.uuid4()

        result = process_risk_after_commit(
            decision_id=decision_id
        )

        self.assertTrue(result)

        processor.assert_called_once_with(
            decision_id
        )

    @patch(
        "modules.risk.integration.logger"
    )
    @patch(
        "modules.risk.integration."
        "process_moderation_decision",
        side_effect=RiskStateError(
            "estado Risk incompatible"
        ),
    )
    def test_domain_error_is_isolated(
        self,
        processor,
        logger,
    ):
        decision_id = uuid.uuid4()

        result = process_risk_after_commit(
            decision_id=decision_id
        )

        self.assertFalse(result)

        processor.assert_called_once_with(
            decision_id
        )

        logger.error.assert_called_once()

        logged_args = (
            logger.error.call_args.args
        )

        self.assertIn(
            decision_id,
            logged_args,
        )
        self.assertIn(
            "RiskStateError",
            logged_args,
        )

        logger.exception.assert_not_called()

    @patch(
        "modules.risk.integration.logger"
    )
    @patch(
        "modules.risk.integration."
        "process_moderation_decision",
        side_effect=RuntimeError(
            "unexpected infrastructure failure"
        ),
    )
    def test_unexpected_error_is_isolated(
        self,
        processor,
        logger,
    ):
        decision_id = uuid.uuid4()

        result = process_risk_after_commit(
            decision_id=decision_id
        )

        self.assertFalse(result)

        processor.assert_called_once_with(
            decision_id
        )

        logger.error.assert_called_once()

        logged_args = (
            logger.error.call_args.args
        )

        self.assertIn(
            decision_id,
            logged_args,
        )
        self.assertIn(
            "RuntimeError",
            logged_args,
        )

        logger.exception.assert_not_called()

    @patch(
        "modules.risk.integration."
        "process_moderation_decision"
    )
    def test_unexpected_error_log_does_not_expose_exception_message(
        self,
        processor,
    ):
        decision_id = uuid.uuid4()
        sensitive_marker = (
            "SENSITIVE_RISK_LOG_SENTINEL"
        )

        processor.side_effect = RuntimeError(
            sensitive_marker
        )

        with self.assertLogs(
            "modules.risk.integration",
            level="ERROR",
        ) as captured:
            result = process_risk_after_commit(
                decision_id=decision_id
            )

        self.assertFalse(result)

        logged = "\n".join(
            captured.output
        )

        self.assertIn(
            str(decision_id),
            logged,
        )
        self.assertIn(
            "RuntimeError",
            logged,
        )
        self.assertNotIn(
            sensitive_marker,
            logged,
        )

    @patch(
        "modules.risk.integration."
        "process_moderation_decision"
    )
    def test_adapter_signature_transports_only_decision_id(
        self,
        processor,
    ):
        decision_id = uuid.uuid4()

        process_risk_after_commit(
            decision_id=decision_id
        )

        args, kwargs = processor.call_args

        self.assertEqual(
            args,
            (decision_id,),
        )
        self.assertEqual(
            kwargs,
            {},
        )
