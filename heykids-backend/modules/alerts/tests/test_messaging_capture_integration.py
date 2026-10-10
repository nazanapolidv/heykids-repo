"""M7.3-2B: pruebas de captura histórica a través del SEND real de Messaging.

Se reutilizan las fixtures de regresión M5. No se crean alertas ni permisos
para tutores: los snapshots solamente documentan candidatos históricos.
"""

import uuid
from unittest.mock import patch

from django.db import IntegrityError
from django.test import TestCase

from modules.alerts.models import AlertAudienceAtEvent, AlertAudienceCapture
from modules.messaging.crypto import EnvKeyProvider
from modules.messaging.exceptions import MessageBlockedError
from modules.messaging.models import Conversation, Message
from modules.messaging.services import send_message
from modules.messaging.tests.test_m5_child_adult_moderation import (
    ChildAdultModerationFixtureMixin,
)
from modules.messaging.tests.test_m5_child_child_moderation import (
    ChildChildModerationFixtureMixin,
)
from modules.moderation.models import ModerationDecision


PRIORITY_TEXT = "Me dijo: te voy a matar"
BLOCKED_TEXT = "Te voy a matar"


class ChildChildAudienceIntegrationTests(ChildChildModerationFixtureMixin, TestCase):
    fixture_prefix = "m7.2b.cc"

    def setUp(self):
        self.provider = EnvKeyProvider()

    def _send(self, *, body, client_message_id=None):
        return send_message(
            conversation_id=self.conversation.pk,
            sender=self.child_a,
            body=body,
            client_message_id=client_message_id or uuid.uuid4(),
            key_provider=self.provider,
        )

    def _assert_two_complete_snapshots(self, decision):
        captures = list(
            AlertAudienceCapture.objects.filter(moderation_decision=decision)
        )
        self.assertEqual(len(captures), 2)
        by_child = {capture.subject_child_id: capture for capture in captures}
        self.assertEqual(set(by_child), {self.child_a.pk, self.child_b.pk})
        for child, family, expected in (
            (self.child_a, self.family_a, {self.primary_a.pk, self.secondary_a.pk}),
            (self.child_b, self.family_b, {self.primary_b.pk, self.secondary_b.pk}),
        ):
            capture = by_child[child.pk]
            self.assertEqual(capture.family_id, family.pk)
            self.assertIsNotNone(capture.completed_at)
            self.assertEqual(
                set(capture.candidates.values_list("guardian_id", flat=True)),
                expected,
            )
        self.assertEqual(AlertAudienceAtEvent.objects.count(), 4)

    def test_cc_priority_send_captures_both_children_and_their_own_guardians(self):
        sent = self._send(body=PRIORITY_TEXT)
        decision = ModerationDecision.objects.get(message=sent.message)
        self.assertTrue(decision.signals.exists())
        self._assert_two_complete_snapshots(decision)

    def test_cc_blocked_send_captures_both_children_without_message(self):
        identifier = uuid.uuid4()
        with self.assertRaises(MessageBlockedError):
            self._send(body=BLOCKED_TEXT, client_message_id=identifier)
        decision = ModerationDecision.objects.get(
            sender=self.child_a, client_message_id=identifier
        )
        self.assertIsNone(decision.message_id)
        self.assertFalse(Message.objects.exists())
        self._assert_two_complete_snapshots(decision)

    def test_cc_allow_without_signals_does_not_create_snapshots(self):
        sent = self._send(body="Hola, ¿cómo estás?")
        decision = ModerationDecision.objects.get(message=sent.message)
        self.assertFalse(decision.signals.exists())
        self.assertFalse(AlertAudienceCapture.objects.exists())

    def test_cc_replay_does_not_invoke_capture_again(self):
        identifier = uuid.uuid4()
        first = self._send(body=PRIORITY_TEXT, client_message_id=identifier)
        decision = ModerationDecision.objects.get(message=first.message)
        original_ids = set(
            AlertAudienceCapture.objects.filter(moderation_decision=decision)
            .values_list("id", flat=True)
        )
        with patch(
            "modules.messaging.services.try_capture_audience_for_new_decision"
        ) as capture:
            replay = self._send(body=PRIORITY_TEXT, client_message_id=identifier)
        self.assertFalse(replay.created)
        capture.assert_not_called()
        self.assertEqual(
            original_ids,
            set(
                AlertAudienceCapture.objects.filter(moderation_decision=decision)
                .values_list("id", flat=True)
            ),
        )

    def test_cc_blocked_replay_does_not_capture_again(self):
        identifier = uuid.uuid4()
        with self.assertRaises(MessageBlockedError):
            self._send(body=BLOCKED_TEXT, client_message_id=identifier)
        decision = ModerationDecision.objects.get(
            sender=self.child_a, client_message_id=identifier
        )
        original_ids = set(
            AlertAudienceCapture.objects.filter(moderation_decision=decision)
            .values_list("id", flat=True)
        )
        self.assertEqual(len(original_ids), 2)
        with patch(
            "modules.messaging.services.try_capture_audience_for_new_decision"
        ) as capture:
            with self.assertRaises(MessageBlockedError):
                self._send(body=BLOCKED_TEXT, client_message_id=identifier)
        capture.assert_not_called()
        self.assertEqual(
            original_ids,
            set(
                AlertAudienceCapture.objects.filter(moderation_decision=decision)
                .values_list("id", flat=True)
            ),
        )

    def test_cc_capture_error_does_not_rollback_admitted_message_or_m5(self):
        with patch(
            "modules.alerts.capture_services.AlertAudienceAtEvent.objects.bulk_create",
            side_effect=IntegrityError("fallo sintético de captura"),
        ), patch("modules.alerts.capture_integration.logger") as logger:
            sent = self._send(body=PRIORITY_TEXT)
        decision = ModerationDecision.objects.get(message=sent.message)
        self.assertTrue(Message.objects.filter(pk=sent.message.pk).exists())
        self.assertTrue(decision.signals.exists())
        self.assertFalse(AlertAudienceCapture.objects.filter(
            moderation_decision=decision
        ).exists())
        self.assertFalse(AlertAudienceAtEvent.objects.exists())
        logger.error.assert_called_once()

    def test_cc_outer_rollback_removes_snapshot_and_m5(self):
        original_save = Conversation.save

        def fail_on_sequence_update(instance, *args, **kwargs):
            if (instance.pk == self.conversation.pk
                    and instance.next_message_sequence == 2):
                raise RuntimeError("rollback sintético")
            return original_save(instance, *args, **kwargs)

        with patch.object(Conversation, "save", new=fail_on_sequence_update):
            with self.assertRaises(RuntimeError):
                self._send(body=PRIORITY_TEXT)
        self.assertFalse(ModerationDecision.objects.exists())
        self.assertFalse(AlertAudienceCapture.objects.exists())
        self.assertFalse(AlertAudienceAtEvent.objects.exists())
        self.assertFalse(Message.objects.exists())


class ChildAdultAudienceIntegrationTests(ChildAdultModerationFixtureMixin, TestCase):
    def setUp(self):
        self.create_fixture(prefix=f"m7.2b.ca.{uuid.uuid4().hex[:8]}")

    def _capture_for(self, decision):
        capture = AlertAudienceCapture.objects.get(moderation_decision=decision)
        self.assertEqual(capture.subject_child_id, self.child.pk)
        self.assertEqual(capture.family_id, self.family.pk)
        self.assertIsNotNone(capture.completed_at)
        self.assertEqual(
            AlertAudienceCapture.objects.filter(moderation_decision=decision).count(),
            1,
        )
        return capture

    def test_ca_child_to_guardian_priority_send_has_one_child_snapshot(self):
        conversation = self.resolve_guardian_conversation()
        sent = self.send(conversation, sender=self.child, body=PRIORITY_TEXT)
        decision = ModerationDecision.objects.get(message=sent.message)
        capture = self._capture_for(decision)
        self.assertEqual(
            set(capture.candidates.values_list("guardian_id", flat=True)),
            {self.primary.pk},
        )

    def test_ca_guardian_to_child_block_has_snapshot_but_no_message(self):
        conversation = self.resolve_guardian_conversation()
        identifier = uuid.uuid4()
        with self.assertRaises(MessageBlockedError):
            self.send(
                conversation,
                sender=self.primary,
                body=BLOCKED_TEXT,
                client_message_id=identifier,
            )
        decision = ModerationDecision.objects.get(
            sender=self.primary, client_message_id=identifier
        )
        self.assertIsNone(decision.message_id)
        capture = self._capture_for(decision)
        # Evidencia de tutela previa; NO significa permiso para recibir alertas.
        self.assertEqual(
            set(capture.candidates.values_list("guardian_id", flat=True)),
            {self.primary.pk},
        )
        self.assertFalse(Message.objects.exists())

    def test_ca_non_guardian_adult_block_records_only_guardians(self):
        self.double_guardianship()
        self.authorized_adult()
        conversation = self.resolve_authorized_adult_conversation()
        identifier = uuid.uuid4()
        with self.assertRaises(MessageBlockedError):
            self.send(
                conversation,
                sender=self.adult,
                body=BLOCKED_TEXT,
                client_message_id=identifier,
            )
        decision = ModerationDecision.objects.get(
            sender=self.adult, client_message_id=identifier
        )
        capture = self._capture_for(decision)
        self.assertEqual(
            set(capture.candidates.values_list("guardian_id", flat=True)),
            {self.primary.pk, self.secondary.pk},
        )
        self.assertNotIn(
            self.adult.pk,
            set(capture.candidates.values_list("guardian_id", flat=True)),
        )

    def test_ca_child_to_authorized_adult_priority_uses_guardian_audience(self):
        self.double_guardianship()
        self.authorized_adult()
        conversation = self.resolve_authorized_adult_conversation()
        sent = self.send(conversation, sender=self.child, body=PRIORITY_TEXT)
        decision = ModerationDecision.objects.get(message=sent.message)
        self.assertTrue(decision.signals.exists())
        capture = self._capture_for(decision)
        self.assertEqual(
            set(capture.candidates.values_list("guardian_id", flat=True)),
            {self.primary.pk, self.secondary.pk},
        )
        self.assertNotIn(
            self.adult.pk,
            set(capture.candidates.values_list("guardian_id", flat=True)),
        )

    def test_ca_new_guardian_is_not_added_to_original_capture_on_replay(self):
        conversation = self.resolve_guardian_conversation()
        identifier = uuid.uuid4()
        sent = self.send(
            conversation,
            sender=self.child,
            body=PRIORITY_TEXT,
            client_message_id=identifier,
        )
        decision = ModerationDecision.objects.get(message=sent.message)
        capture = self._capture_for(decision)
        original_id = capture.pk
        self.assertEqual(
            set(capture.candidates.values_list("guardian_id", flat=True)),
            {self.primary.pk},
        )
        later_relationship = self.double_guardianship()
        with patch(
            "modules.messaging.adult_message_services."
            "try_capture_audience_for_new_decision"
        ) as capture_call:
            replay = self.send(
                conversation,
                sender=self.child,
                body=PRIORITY_TEXT,
                client_message_id=identifier,
            )
        self.assertFalse(replay.created)
        capture_call.assert_not_called()
        capture.refresh_from_db()
        self.assertEqual(capture.pk, original_id)
        self.assertNotIn(
            later_relationship.pk,
            set(capture.candidates.values_list(
                "guardian_relationship_id", flat=True
            )),
        )
        self.assertEqual(capture.candidates.count(), 1)

    def test_ca_capture_failure_does_not_rollback_blocked_m5_decision(self):
        conversation = self.resolve_guardian_conversation()
        identifier = uuid.uuid4()
        with patch(
            "modules.alerts.capture_services.AlertAudienceAtEvent.objects.bulk_create",
            side_effect=IntegrityError("fallo sintético de captura"),
        ), patch("modules.alerts.capture_integration.logger") as logger:
            with self.captureOnCommitCallbacks(execute=False) as callbacks:
                with self.assertRaises(MessageBlockedError):
                    self.send(
                        conversation,
                        sender=self.child,
                        body=BLOCKED_TEXT,
                        client_message_id=identifier,
                    )
        decision = ModerationDecision.objects.get(
            sender=self.child, client_message_id=identifier
        )
        self.assertTrue(decision.signals.exists())
        self.assertIsNone(decision.message_id)
        self.assertFalse(AlertAudienceCapture.objects.exists())
        self.assertFalse(AlertAudienceAtEvent.objects.exists())
        self.assertEqual(len(callbacks), 1)
        logger.error.assert_called_once()

    def test_ca_blocked_replay_does_not_capture_again(self):
        conversation = self.resolve_guardian_conversation()
        identifier = uuid.uuid4()
        with self.assertRaises(MessageBlockedError):
            self.send(
                conversation,
                sender=self.child,
                body=BLOCKED_TEXT,
                client_message_id=identifier,
            )
        decision = ModerationDecision.objects.get(
            sender=self.child, client_message_id=identifier
        )
        capture = self._capture_for(decision)
        with patch(
            "modules.messaging.adult_message_services."
            "try_capture_audience_for_new_decision"
        ) as capture_call:
            with self.assertRaises(MessageBlockedError):
                self.send(
                    conversation,
                    sender=self.child,
                    body=BLOCKED_TEXT,
                    client_message_id=identifier,
                )
        capture_call.assert_not_called()
        self.assertEqual(
            AlertAudienceCapture.objects.get(moderation_decision=decision).pk,
            capture.pk,
        )
        self.assertEqual(capture.candidates.count(), 1)

    def test_ca_allow_without_signals_does_not_create_snapshots(self):
        conversation = self.resolve_guardian_conversation()
        sent = self.send(conversation, sender=self.child, body="Hola tutor")
        decision = ModerationDecision.objects.get(message=sent.message)
        self.assertFalse(decision.signals.exists())
        self.assertFalse(AlertAudienceCapture.objects.exists())
