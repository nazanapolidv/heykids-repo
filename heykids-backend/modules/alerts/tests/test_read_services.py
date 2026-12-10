"""M7.2: revalidación de permisos al leer metadatos."""

import uuid

from django.test import TestCase
from django.utils import timezone

from modules.accounts.models import User
from modules.alerts.materialization_services import (
    materialize_alerts_for_decision,
)
from modules.alerts.models import (
    Alert,
    AlertAudienceCapture,
    AlertRecipient,
)
from modules.alerts.read_services import (
    AuthorizedAlertSummary,
    get_authorized_alert_summary,
    list_authorized_alert_summaries,
    mark_alert_read,
)
from modules.alerts.recipient_services import select_alert_recipients
from modules.families.models import (
    GuardianRelationship,
    RelationshipStatus,
)
from modules.messaging.crypto import EnvKeyProvider
from modules.messaging.services import send_message
from modules.messaging.tests.test_m5_child_child_moderation import (
    ChildChildModerationFixtureMixin,
)
from modules.moderation.models import ModerationDecision


PRIORITY_TEXT = "Me dijo: te voy a matar"


class AuthorizedAlertSummaryTests(
    ChildChildModerationFixtureMixin,
    TestCase,
):
    fixture_prefix = "m7.read"

    def setUp(self):
        sent = send_message(
            conversation_id=self.conversation.pk,
            sender=self.child_a,
            body=PRIORITY_TEXT,
            client_message_id=uuid.uuid4(),
            key_provider=EnvKeyProvider(),
        )

        decision = ModerationDecision.objects.get(
            message=sent.message
        )

        materialize_alerts_for_decision(
            decision_id=decision.pk
        )

        self.alert = Alert.objects.filter(
            trigger_decision=decision
        ).order_by("pk").first()

        self.assertIsNotNone(self.alert)

        result = select_alert_recipients(
            alert_id=self.alert.pk
        )

        self.assertEqual(result.created, 2)

        self.guardian_id = result.active_recipient_ids[0]
        self.grant = AlertRecipient.objects.get(
            alert=self.alert,
            recipient_id=self.guardian_id,
        )

    def _read(self, guardian_id=None):
        return get_authorized_alert_summary(
            alert_id=self.alert.pk,
            guardian_id=guardian_id or self.guardian_id,
        )


    def test_alert_recipient_row_lock_scope(self):
        """PGQA-INC-004: avoid locking historical audience rows."""
        import re
        from django.db import connection

        recipient_locks = []
        family_locks = []

        def verify(execute, sql, params, many, context):
            statement = str(sql).strip()

            if re.search(r"\bFOR\s+UPDATE\b", statement, re.I):
                if re.search(
                    r'\bFROM\s+"alerts_alertrecipient"',
                    statement,
                    re.I,
                ):
                    self.assertRegex(
                        statement,
                        r'FOR UPDATE OF "alerts_alertrecipient"\s*$',
                    )
                    recipient_locks.append(True)

                elif re.search(
                    r'\bFROM\s+"families_family"',
                    statement,
                    re.I,
                ):
                    self.assertNotRegex(statement, r"\bJOIN\b")
                    family_locks.append(True)

            return execute(sql, params, many, context)

        with connection.execute_wrapper(verify):
            result = mark_alert_read(
                alert_id=self.alert.pk,
                guardian_id=self.guardian_id,
            )

        self.assertIsNotNone(result)
        self.assertIsNotNone(result.read_at)

        self.grant.refresh_from_db()
        self.assertEqual(self.grant.read_at, result.read_at)

        self.assertEqual(len(recipient_locks), 1)
        self.assertEqual(len(family_locks), 1)

    def test_current_guardian_can_read_summary(self):
        result = self._read()

        self.assertIsInstance(
            result,
            AuthorizedAlertSummary,
        )
        self.assertEqual(result.alert_id, self.alert.pk)
        self.assertEqual(
            result.subject_child_id,
            self.alert.subject_child_id,
        )
        self.assertEqual(
            result.event_at,
            self.alert.trigger_decision.created_at,
        )
        self.assertIsNone(result.read_at)

    def test_guardian_from_other_family_is_denied(self):
        outsider = (
            self.primary_b
            if self.alert.subject_child_id == self.child_a.pk
            else self.primary_a
        )

        self.assertIsNone(
            self._read(guardian_id=outsider.pk)
        )

    def test_revoked_relationship_blocks_read_immediately(self):
        relationship = self.grant.audience_candidate.guardian_relationship

        GuardianRelationship.objects.filter(
            pk=relationship.pk
        ).update(
            status=RelationshipStatus.REVOKED,
            revoked_at=timezone.now(),
            revoked_by_id=relationship.guardian_id,
        )

        # No ejecutamos la reconciliación de destinatarios.
        # El grant aún figura como no revocado.
        self.grant.refresh_from_db()
        self.assertIsNone(self.grant.access_revoked_at)

        self.assertIsNone(self._read())

    def test_revoked_grant_blocks_read(self):
        AlertRecipient.objects.filter(
            pk=self.grant.pk
        ).update(
            access_revoked_at=timezone.now()
        )

        self.assertIsNone(self._read())

    def test_inactive_guardian_blocks_read(self):
        User.objects.filter(
            pk=self.guardian_id
        ).update(is_active=False)

        self.assertIsNone(self._read())

    def test_incomplete_capture_blocks_read(self):
        AlertAudienceCapture.objects.filter(
            moderation_decision=self.alert.trigger_decision,
            subject_child_id=self.alert.subject_child_id,
        ).update(completed_at=None)

        self.assertIsNone(self._read())


    def test_mark_read_is_idempotent(self):
        first = mark_alert_read(
            alert_id=self.alert.pk,
            guardian_id=self.guardian_id,
        )

        self.assertIsNotNone(first)
        self.assertIsNotNone(first.read_at)

        second = mark_alert_read(
            alert_id=self.alert.pk,
            guardian_id=self.guardian_id,
        )

        self.assertEqual(first.read_at, second.read_at)

        self.grant.refresh_from_db()
        self.assertEqual(self.grant.read_at, first.read_at)

    def test_mark_read_denied_after_guardianship_revocation(self):
        relationship = self.grant.audience_candidate.guardian_relationship

        GuardianRelationship.objects.filter(
            pk=relationship.pk,
        ).update(
            status=RelationshipStatus.REVOKED,
            revoked_at=timezone.now(),
            revoked_by_id=relationship.guardian_id,
        )

        self.assertIsNone(
            mark_alert_read(
                alert_id=self.alert.pk,
                guardian_id=self.guardian_id,
            )
        )

        self.grant.refresh_from_db()
        self.assertIsNone(self.grant.read_at)

    def test_mark_read_denied_for_inactive_account(self):
        User.objects.filter(
            pk=self.guardian_id,
        ).update(is_active=False)

        self.assertIsNone(
            mark_alert_read(
                alert_id=self.alert.pk,
                guardian_id=self.guardian_id,
            )
        )

        self.grant.refresh_from_db()
        self.assertIsNone(self.grant.read_at)

    def test_list_filters_revoked_relationship(self):
        summaries, next_offset = list_authorized_alert_summaries(
            guardian_id=self.guardian_id,
        )

        self.assertEqual(
            [item.alert_id for item in summaries],
            [self.alert.pk],
        )
        self.assertIsNone(next_offset)

        relationship = self.grant.audience_candidate.guardian_relationship

        GuardianRelationship.objects.filter(
            pk=relationship.pk,
        ).update(
            status=RelationshipStatus.REVOKED,
            revoked_at=timezone.now(),
            revoked_by_id=relationship.guardian_id,
        )

        summaries, next_offset = list_authorized_alert_summaries(
            guardian_id=self.guardian_id,
        )

        self.assertEqual(summaries, ())
        self.assertIsNone(next_offset)
