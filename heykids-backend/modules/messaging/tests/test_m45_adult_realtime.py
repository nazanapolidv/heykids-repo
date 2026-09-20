"""M4.5.17C4: tickets ADULT y entrega realtime con autorización vigente."""
import json
import secrets
import time
import uuid
from unittest.mock import patch

from asgiref.sync import async_to_sync

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import AccessToken

from modules.accounts.models import User
from modules.contacts.adult_models import (
    AdultContactRelationship, AdultContactRelationshipStatus, AdultContactRequest,
)
from modules.families.models import (
    Family, FamilyMembership, GuardianRelationship, GuardianRole, RelationshipStatus,
)
from modules.messaging.adult_conversation_services import resolve_child_adult_conversation
from modules.messaging.adult_message_services import send_child_adult_message
from modules.messaging.adult_realtime_services import get_realtime_message_for_participant
from modules.messaging.ws_auth import IssuedWSTicket, consume_ws_ticket
from modules.messaging import ws_auth


class M45AdultRealtimeTests(TestCase):
    def setUp(self):
        self.primary = User.objects.create_adult(
            email='m45.c4.primary@example.com', alias='m45.c4.primary',
            password='SecurePassword123!',
        )
        self.secondary = User.objects.create_adult(
            email='m45.c4.secondary@example.com', alias='m45.c4.secondary',
            password='SecurePassword123!',
        )
        self.adult = User.objects.create_adult(
            email='m45.c4.adult@example.com', alias='m45.c4.adult',
            password='SecurePassword123!',
        )
        self.outsider = User.objects.create_adult(
            email='m45.c4.outsider@example.com', alias='m45.c4.outsider',
            password='SecurePassword123!',
        )
        self.child = User.objects.create_child(alias='m45.c4.child')
        self.family = Family.objects.create(name='M45 C4', created_by=self.primary)
        for user in (self.primary, self.secondary, self.child):
            FamilyMembership.objects.create(family=self.family, user=user)
        self.guardian = GuardianRelationship.objects.create(
            family=self.family, guardian=self.primary, child=self.child,
            role=GuardianRole.PRIMARY, created_by=self.primary,
        )
        self.client = APIClient()
        throttler = patch('modules.messaging.api.throttling._consume')
        throttler.start()
        self.addCleanup(throttler.stop)

    def _create_message(self, *, adult):
        conversation = resolve_child_adult_conversation(
            child=self.child, adult_id=adult.pk,
        ).conversation
        message = send_child_adult_message(
            conversation_id=conversation.pk, sender=self.child,
            body='mensaje para realtime', client_message_id=uuid.uuid4(),
        ).message
        return conversation, message

    def _get(self, *, actor, conversation, message):
        return get_realtime_message_for_participant(
            actor=actor, conversation_id=conversation.pk, message_id=message.pk,
        )

    def test_c4_001_guardian_and_child_receive_current_event(self):
        conversation, message = self._create_message(adult=self.primary)
        child_view = self._get(actor=self.child, conversation=conversation, message=message)
        guardian_view = self._get(actor=self.primary, conversation=conversation, message=message)
        self.assertEqual(child_view.message.body, 'mensaje para realtime')
        self.assertTrue(child_view.message.sent_by_me)
        self.assertEqual(guardian_view.message.body, 'mensaje para realtime')
        self.assertFalse(guardian_view.message.sent_by_me)
        self.assertIsNone(guardian_view.message.client_message_id)
        self.assertIsNotNone(child_view.message.client_message_id)

    def test_c4_002_revoked_guardian_event_not_delivered_to_either(self):
        conversation, message = self._create_message(adult=self.primary)
        GuardianRelationship.objects.filter(pk=self.guardian.pk).update(
            status=RelationshipStatus.REVOKED,
            revoked_by=self.primary, revoked_at=timezone.now(),
        )
        self.assertIsNone(self._get(actor=self.primary, conversation=conversation, message=message))
        self.assertIsNone(self._get(actor=self.child, conversation=conversation, message=message))

    def test_c4_003_suspend_contact_blocks_queued_event(self):
        GuardianRelationship.objects.create(
            family=self.family, guardian=self.secondary, child=self.child,
            role=GuardianRole.SECONDARY, created_by=self.primary,
        )
        now = timezone.now()
        request = AdultContactRequest.objects.create(
            family=self.family, child=self.child, adult=self.adult,
            requested_by=self.primary, operation='ADD', status='APPROVED',
            adult_decision='ACCEPTED', adult_decided_at=now, resolved_at=now,
        )
        relationship = AdultContactRelationship.objects.create(
            child=self.child, adult=self.adult, source_request=request,
        )
        conversation, message = self._create_message(adult=self.adult)
        self.assertIsNotNone(self._get(actor=self.adult, conversation=conversation, message=message))
        AdultContactRelationship.objects.filter(pk=relationship.pk).update(
            status=AdultContactRelationshipStatus.SUSPENDED,
        )
        self.assertIsNone(self._get(actor=self.adult, conversation=conversation, message=message))
        self.assertIsNone(self._get(actor=self.child, conversation=conversation, message=message))

    def test_c4_004_outsider_cannot_retrieve_event(self):
        conversation, message = self._create_message(adult=self.primary)
        self.assertIsNone(self._get(actor=self.outsider, conversation=conversation, message=message))
        self.assertIsNone(get_realtime_message_for_participant(
            actor=self.primary, conversation_id=conversation.pk,
            message_id=uuid.uuid4(),
        ))

    def test_c4_005_adult_ticket_route_and_legacy_child_contract(self):
        self.client.credentials(HTTP_AUTHORIZATION=f'Bearer {AccessToken.for_user(self.primary)}')
        with patch('modules.messaging.api.views.issue_ws_ticket') as issue:
            issue.return_value = IssuedWSTicket(ticket='opaque-ticket', expires_in=60)
            response = self.client.post(reverse('messaging:adult-ws-ticket'), {}, format='json')
            self.assertEqual(response.status_code, 200, getattr(response, 'data', None))
            self.assertEqual(response.data['ticket'], 'opaque-ticket')
            issue.assert_called_once()
            legacy = self.client.post(reverse('messaging:ws-ticket'), {}, format='json')
            self.assertEqual(legacy.status_code, 403)
            self.assertEqual(issue.call_count, 1)
        self.client.credentials(HTTP_AUTHORIZATION=f'Bearer {AccessToken.for_user(self.child)}')
        denied = self.client.post(reverse('messaging:adult-ws-ticket'), {}, format='json')
        self.assertEqual(denied.status_code, 403)

    def test_c4_006_consumed_ticket_rechecks_adult_active_status(self):
        raw_ticket = secrets.token_urlsafe(ws_auth.WS_TICKET_BYTES)
        payload = json.dumps({
            'user_id': str(self.primary.pk),
            'access_expires_at': int(time.time()) + 120,
            'issued_at': int(time.time()),
        })
        with patch('modules.messaging.ws_auth._redis_client') as client:
            client.return_value.getdel.return_value = payload
            result = consume_ws_ticket(raw_ticket=raw_ticket)
            self.assertEqual(result.user.pk, self.primary.pk)
            User.objects.filter(pk=self.primary.pk).update(is_active=False)
            self.assertIsNone(consume_ws_ticket(raw_ticket=raw_ticket))

    def test_c4_007_consumer_adapter_uses_current_participant(self):
        from modules.messaging import consumers
        marker = object()
        conversation_id = uuid.uuid4()
        message_id = uuid.uuid4()
        with patch.object(
            consumers, 'get_realtime_message_for_participant', return_value=marker,
        ) as fresh:
            result = async_to_sync(consumers._get_realtime_message)(
                child=self.primary,
                conversation_id=str(conversation_id),
                message_id=str(message_id),
            )
        self.assertIs(result, marker)
        fresh.assert_called_once_with(
            actor=self.primary,
            conversation_id=str(conversation_id),
            message_id=str(message_id),
        )
