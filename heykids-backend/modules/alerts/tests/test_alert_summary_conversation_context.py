"""Contrato de contexto navegable para resúmenes autorizados M7."""

from datetime import datetime, timezone
from types import SimpleNamespace
from uuid import uuid4

from django.test import SimpleTestCase

from modules.alerts.api.serializers import AlertSummarySerializer
from modules.alerts.read_services import _summary


class AlertSummaryConversationContextTests(SimpleTestCase):

    def _make_grant(self, *, read_at=None):
        conversation_id = uuid4()

        decision = SimpleNamespace(
            conversation_id=conversation_id,
            created_at=datetime(
                2026, 11, 15, 12, 0,
                tzinfo=timezone.utc,
            ),
            # Simula un SEND bloqueado: no hay mensaje durable.
            message=None,
        )

        alert = SimpleNamespace(
            pk=uuid4(),
            subject_child_id=uuid4(),
            trigger_decision=decision,
        )

        grant = SimpleNamespace(
            alert=alert,
            granted_at=datetime(
                2026, 11, 15, 12, 1,
                tzinfo=timezone.utc,
            ),
            read_at=read_at,
        )

        return grant, conversation_id

    def test_blocked_send_keeps_conversation_context(self):
        grant, conversation_id = self._make_grant()

        summary = _summary(grant)
        data = AlertSummarySerializer(summary).data

        self.assertEqual(
            summary.conversation_id,
            conversation_id,
        )
        self.assertEqual(
            data["conversation_id"],
            str(conversation_id),
        )
        self.assertIsNone(data["read_at"])

        # Contrato de privacidad: campos permitidos únicamente.
        self.assertEqual(
            set(data),
            {
                "alert_id",
                "subject_child_id",
                "conversation_id",
                "event_at",
                "granted_at",
                "read_at",
            },
        )

    def test_read_summary_preserves_conversation_context(self):
        read_at = datetime(
            2026, 11, 15, 13, 0,
            tzinfo=timezone.utc,
        )

        grant, conversation_id = self._make_grant(
            read_at=read_at,
        )

        data = AlertSummarySerializer(
            _summary(grant)
        ).data

        self.assertEqual(
            data["conversation_id"],
            str(conversation_id),
        )
        self.assertIsNotNone(data["read_at"])
