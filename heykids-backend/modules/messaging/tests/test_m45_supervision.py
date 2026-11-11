
"""M4.5.19 — Pruebas HTTP de supervisión parental."""

import uuid
from unittest.mock import patch

from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import AccessToken

from modules.accounts.models import User
from modules.audit.models import AuditEvent
from modules.families.models import (
    Family,
    FamilyMembership,
    GuardianRelationship,
    GuardianRole,
    RelationshipStatus,
)
from modules.messaging.models import Conversation, Message, ConversationType
from modules.messaging.pagination import encode_conversation_cursor


@override_settings(M45_SUPERVISION_API_ENABLED=True)
class M45SupervisionHTTPTests(TestCase):

    def setUp(self):
        self.primary = User.objects.create_adult(
            email="supervision.primary@example.com",
            alias="supervision.primary",
            password="SecurePassword123!",
        )

        self.secondary = User.objects.create_adult(
            email="supervision.secondary@example.com",
            alias="supervision.secondary",
            password="SecurePassword123!",
        )

        self.outsider = User.objects.create_adult(
            email="supervision.outsider@example.com",
            alias="supervision.outsider",
            password="SecurePassword123!",
        )

        self.child = User.objects.create_child(
            alias="supervision.child",
        )

        self.family = Family.objects.create(
            name="Supervision Family",
            created_by=self.primary,
        )

        for member in (
            self.primary,
            self.secondary,
            self.child,
        ):
            FamilyMembership.objects.create(
                family=self.family,
                user=member,
            )

        self.primary_relationship = GuardianRelationship.objects.create(
            family=self.family,
            guardian=self.primary,
            child=self.child,
            role=GuardianRole.PRIMARY,
            created_by=self.primary,
        )

        self.secondary_relationship = GuardianRelationship.objects.create(
            family=self.family,
            guardian=self.secondary,
            child=self.child,
            role=GuardianRole.SECONDARY,
            created_by=self.primary,
        )

        self.client = APIClient()

        throttle = patch(
            "modules.messaging.api.throttling._consume"
        )
        throttle.start()
        self.addCleanup(throttle.stop)

    def auth(self, user):
        self.client.credentials(
            HTTP_AUTHORIZATION=(
                f"Bearer {AccessToken.for_user(user)}"
            )
        )

    def list_url(self, child_id=None):
        return reverse(
            "messaging:supervision-conversation-list",
            kwargs={
                "child_id": child_id or self.child.pk,
            },
        )

    def detail_url(self, conversation_id, child_id=None):
        return reverse(
            "messaging:supervision-conversation-detail",
            kwargs={
                "child_id": child_id or self.child.pk,
                "conversation_id": conversation_id,
            },
        )

    def messages_url(self, conversation_id, child_id=None):
        return reverse(
            "messaging:supervision-conversation-messages",
            kwargs={
                "child_id": child_id or self.child.pk,
                "conversation_id": conversation_id,
            },
        )

    def resolve_adult_conversation(self, adult):
        self.auth(self.child)

        response = self.client.post(
            reverse(
                "messaging:adult-conversation-resolve"
            ),
            {
                "adult_id": str(adult.pk),
            },
            format="json",
        )

        self.assertIn(
            response.status_code,
            (200, 201),
            response.data,
        )

        return response.data["id"]

    def send_message(
        self,
        conversation_id,
        sender,
        body,
    ):
        self.auth(sender)

        response = self.client.post(
            reverse(
                "messaging:adult-conversation-messages",
                kwargs={
                    "conversation_id": conversation_id,
                },
            ),
            {
                "body": body,
                "client_message_id": str(uuid.uuid4()),
            },
            format="json",
        )

        self.assertEqual(
            response.status_code,
            201,
            response.data,
        )

        return response

    def test_primary_can_read_child_conversation(self):
        conversation_id = self.resolve_adult_conversation(
            self.secondary
        )

        self.send_message(
            conversation_id,
            self.child,
            "Hola, tutor secundario",
        )

        self.auth(self.primary)

        response = self.client.get(
            self.messages_url(conversation_id)
        )

        self.assertEqual(
            response.status_code,
            200,
            response.data,
        )

        self.assertEqual(
            len(response.data["results"]),
            1,
        )

        self.assertEqual(
            response.data["results"][0]["body"],
            "Hola, tutor secundario",
        )

        self.assertEqual(
            response.data["results"][0]["sender_id"],
            str(self.child.pk),
        )

        self.assertNotIn(
            "client_message_id",
            response.data["results"][0],
        )

        self.assertNotIn(
            "sent_by_me",
            response.data["results"][0],
        )

    def test_secondary_can_supervise_primary_chat(self):
        conversation_id = self.resolve_adult_conversation(
            self.primary
        )

        self.send_message(
            conversation_id,
            self.primary,
            "Hola desde el tutor principal",
        )

        self.auth(self.secondary)

        response = self.client.get(
            self.messages_url(conversation_id)
        )

        self.assertEqual(
            response.status_code,
            200,
            response.data,
        )

        self.assertEqual(
            response.data["results"][0]["body"],
            "Hola desde el tutor principal",
        )

        self.assertEqual(
            response.data["results"][0]["sender_id"],
            str(self.primary.pk),
        )

    def test_outsider_cannot_supervise(self):
        conversation_id = self.resolve_adult_conversation(
            self.primary
        )

        self.auth(self.outsider)

        response = self.client.get(
            self.messages_url(conversation_id)
        )

        self.assertEqual(
            response.status_code,
            404,
            response.data,
        )

        self.assertEqual(
            AuditEvent.objects.count(),
            0,
        )

    def test_child_cannot_use_parental_supervision(self):
        conversation_id = self.resolve_adult_conversation(
            self.primary
        )

        self.auth(self.child)

        response = self.client.get(
            self.messages_url(conversation_id)
        )

        self.assertEqual(
            response.status_code,
            403,
            response.data,
        )

    def test_revoked_guardian_loses_supervision(self):
        conversation_id = self.resolve_adult_conversation(
            self.primary
        )

        self.send_message(
            conversation_id,
            self.child,
            "Mensaje histórico",
        )

        self.auth(self.secondary)

        before = self.client.get(
            self.messages_url(conversation_id)
        )

        self.assertEqual(
            before.status_code,
            200,
            before.data,
        )

        self.secondary_relationship.status = (
            RelationshipStatus.REVOKED
        )
        self.secondary_relationship.revoked_by = self.primary
        self.secondary_relationship.revoked_at = timezone.now()

        self.secondary_relationship.save(
            update_fields=[
                "status",
                "revoked_by",
                "revoked_at",
            ]
        )

        after = self.client.get(
            self.messages_url(conversation_id)
        )

        self.assertEqual(
            after.status_code,
            404,
            after.data,
        )

        self.assertEqual(
            Message.objects.count(),
            1,
        )

    def test_guardian_can_read_history_after_contact_permission_loss(self):
        """La supervisión no depende de un permiso actual de SEND."""

        conversation_id = self.resolve_adult_conversation(
            self.primary
        )

        self.send_message(
            conversation_id,
            self.child,
            "Mensaje conservado",
        )

        self.primary_relationship.status = (
            RelationshipStatus.REVOKED
        )
        self.primary_relationship.revoked_by = self.secondary
        self.primary_relationship.revoked_at = timezone.now()

        self.primary_relationship.save(
            update_fields=[
                "status",
                "revoked_by",
                "revoked_at",
            ]
        )

        self.auth(self.secondary)

        response = self.client.get(
            self.messages_url(conversation_id)
        )

        self.assertEqual(
            response.status_code,
            200,
            response.data,
        )

        self.assertEqual(
            response.data["results"][0]["body"],
            "Mensaje conservado",
        )

    def test_supervision_creates_append_only_audit_event(self):
        conversation_id = self.resolve_adult_conversation(
            self.primary
        )

        self.send_message(
            conversation_id,
            self.child,
            "Contenido que no debe quedar en Audit",
        )

        self.auth(self.secondary)

        response = self.client.get(
            self.messages_url(conversation_id)
        )

        self.assertEqual(
            response.status_code,
            200,
            response.data,
        )

        event = AuditEvent.objects.get(
            event_type="SUPERVISION_MESSAGES_READ"
        )

        self.assertEqual(
            event.actor_id,
            self.secondary.pk,
        )

        self.assertEqual(
            event.child_id,
            self.child.pk,
        )

        self.assertEqual(
            event.resource_id,
            uuid.UUID(str(conversation_id)),
        )

        self.assertEqual(
            event.metadata,
            {},
        )

        self.assertNotIn(
            "Contenido que no debe quedar en Audit",
            str(event.metadata),
        )

    def test_conversation_list_and_detail(self):
        first_id = self.resolve_adult_conversation(
            self.primary
        )

        second_id = self.resolve_adult_conversation(
            self.secondary
        )

        self.auth(self.primary)

        response = self.client.get(
            self.list_url()
        )

        self.assertEqual(
            response.status_code,
            200,
            response.data,
        )

        received_ids = {
            uuid.UUID(str(item["id"]))
            for item in response.data["results"]
        }

        self.assertEqual(
            received_ids,
            {
                uuid.UUID(str(first_id)),
                uuid.UUID(str(second_id)),
            },
        )

        detail = self.client.get(
            self.detail_url(second_id)
        )

        self.assertEqual(
            detail.status_code,
            200,
            detail.data,
        )

        self.assertEqual(
            detail.data["counterpart_alias"],
            self.secondary.alias,
        )

    def test_messages_are_paginated(self):
        conversation_id = self.resolve_adult_conversation(
            self.primary
        )

        for index in range(3):
            self.send_message(
                conversation_id,
                self.child,
                f"Mensaje {index}",
            )

        self.auth(self.secondary)

        first_page = self.client.get(
            self.messages_url(conversation_id),
            {"limit": 2},
        )

        self.assertEqual(
            first_page.status_code,
            200,
            first_page.data,
        )

        self.assertEqual(
            [
                item["body"]
                for item in first_page.data["results"]
            ],
            ["Mensaje 1", "Mensaje 2"],
        )

        self.assertTrue(
            first_page.data["has_more"]
        )

        second_page = self.client.get(
            self.messages_url(conversation_id),
            {
                "limit": 2,
                "before": first_page.data["next_cursor"],
            },
        )

        self.assertEqual(
            second_page.status_code,
            200,
            second_page.data,
        )

        self.assertEqual(
            [
                item["body"]
                for item in second_page.data["results"]
            ],
            ["Mensaje 0"],
        )

    def test_supervision_is_read_only(self):
        conversation_id = self.resolve_adult_conversation(
            self.secondary
        )

        self.auth(self.primary)

        response = self.client.post(
            self.messages_url(conversation_id),
            {
                "body": "Mensaje no permitido",
                "client_message_id": str(uuid.uuid4()),
            },
            format="json",
        )

        self.assertEqual(
            response.status_code,
            405,
        )

        self.assertEqual(
            response.data["error"]["code"],
            "method_not_allowed",
        )

        self.assertEqual(
            Message.objects.count(),
            0,
        )

    @override_settings(M45_SUPERVISION_API_ENABLED=False)
    def test_feature_flag_disables_supervision(self):
        self.auth(self.primary)

        response = self.client.get(
            self.list_url()
        )

        self.assertEqual(
            response.status_code,
            403,
        )

        self.assertEqual(
            response.data["error"]["code"],
            "feature_disabled",
        )

        self.assertIn(
            "no-store",
            response["Cache-Control"],
        )

        self.assertEqual(
            AuditEvent.objects.count(),
            0,
        )


    @override_settings(M45_SUPERVISION_API_ENABLED=False)
    def test_disabled_flag_is_opaque_to_anonymous_and_child(self):
        self.client.credentials()

        anonymous = self.client.get(self.list_url())

        self.assertEqual(anonymous.status_code, 404)
        self.assertEqual(
            anonymous.data["error"]["code"],
            "resource_not_found",
        )

        self.auth(self.child)

        child = self.client.get(self.list_url())

        self.assertEqual(child.status_code, 404)
        self.assertEqual(
            child.data["error"]["code"],
            "resource_not_found",
        )

        self.assertEqual(AuditEvent.objects.count(), 0)

    @override_settings(M45_SUPERVISION_API_ENABLED=False)
    def test_disabled_flag_is_opaque_to_invalid_and_inactive(self):
        self.client.credentials(
            HTTP_AUTHORIZATION="Bearer invalid-token",
        )

        invalid = self.client.get(self.list_url())

        self.assertEqual(invalid.status_code, 404)
        self.assertEqual(
            invalid.data["error"]["code"],
            "resource_not_found",
        )

        self.auth(self.primary)

        self.primary.is_active = False
        self.primary.save(update_fields=["is_active"])

        inactive = self.client.get(self.list_url())

        self.assertEqual(inactive.status_code, 404)
        self.assertEqual(
            inactive.data["error"]["code"],
            "resource_not_found",
        )

        self.assertEqual(AuditEvent.objects.count(), 0)


    def test_same_family_membership_does_not_grant_supervision(self):
        """Pertenecer a la misma familia no concede tutela sobre el menor."""

        FamilyMembership.objects.create(
            family=self.family,
            user=self.outsider,
        )

        conversation_id = self.resolve_adult_conversation(
            self.primary
        )

        self.auth(self.outsider)

        responses = (
            self.client.get(self.list_url()),
            self.client.get(self.detail_url(conversation_id)),
            self.client.get(self.messages_url(conversation_id)),
        )

        for response in responses:
            self.assertEqual(
                response.status_code,
                404,
                response.data,
            )

        self.assertEqual(
            AuditEvent.objects.count(),
            0,
        )


    def test_guardian_of_another_child_cannot_supervise(self):
        """La tutela sobre otro menor no concede acceso a sus hermanos."""

        other_child = User.objects.create_child(
            alias="supervision.other.child",
        )

        FamilyMembership.objects.create(
            family=self.family,
            user=self.outsider,
        )

        FamilyMembership.objects.create(
            family=self.family,
            user=other_child,
        )

        GuardianRelationship.objects.create(
            family=self.family,
            guardian=self.outsider,
            child=other_child,
            role=GuardianRole.PRIMARY,
            created_by=self.outsider,
        )

        conversation_id = self.resolve_adult_conversation(
            self.primary
        )

        self.auth(self.outsider)

        response = self.client.get(
            self.messages_url(conversation_id)
        )

        self.assertEqual(
            response.status_code,
            404,
            response.data,
        )

        self.assertEqual(
            AuditEvent.objects.count(),
            0,
        )


    def test_cross_family_supervision_is_denied(self):
        """Un tutor no puede consultar conversaciones de otra familia."""

        other_child = User.objects.create_child(
            alias="supervision.external.child",
        )

        other_family = Family.objects.create(
            name="Supervision External Family",
            created_by=self.outsider,
        )

        FamilyMembership.objects.create(
            family=other_family,
            user=self.outsider,
        )

        FamilyMembership.objects.create(
            family=other_family,
            user=other_child,
        )

        GuardianRelationship.objects.create(
            family=other_family,
            guardian=self.outsider,
            child=other_child,
            role=GuardianRole.PRIMARY,
            created_by=self.outsider,
        )

        conversation_id = self.resolve_adult_conversation(
            self.primary
        )

        self.auth(self.primary)

        responses = (
            self.client.get(
                self.list_url(child_id=other_child.pk)
            ),
            self.client.get(
                self.messages_url(
                    conversation_id,
                    child_id=other_child.pk,
                )
            ),
        )

        for response in responses:
            self.assertEqual(
                response.status_code,
                404,
                response.data,
            )

        self.assertEqual(
            AuditEvent.objects.count(),
            0,
        )


    def test_revocation_invalidates_previous_message_cursor(self):
        """Un cursor previo no permite continuar leyendo tras la revocación."""

        conversation_id = self.resolve_adult_conversation(
            self.primary
        )

        for index in range(3):
            self.send_message(
                conversation_id,
                self.child,
                f"Mensaje histórico {index}",
            )

        self.auth(self.secondary)

        first_page = self.client.get(
            self.messages_url(conversation_id),
            {"limit": 1},
        )

        self.assertEqual(
            first_page.status_code,
            200,
            first_page.data,
        )

        self.assertTrue(
            first_page.data["has_more"]
        )

        previous_cursor = first_page.data["next_cursor"]

        audit_count = AuditEvent.objects.count()

        self.secondary_relationship.status = (
            RelationshipStatus.REVOKED
        )

        self.secondary_relationship.revoked_by = self.primary
        self.secondary_relationship.revoked_at = timezone.now()

        self.secondary_relationship.save(
            update_fields=[
                "status",
                "revoked_by",
                "revoked_at",
            ]
        )

        responses = (
            self.client.get(
                self.messages_url(conversation_id),
                {
                    "limit": 1,
                    "before": previous_cursor,
                },
            ),
            self.client.get(
                self.detail_url(conversation_id)
            ),
            self.client.get(
                self.list_url()
            ),
        )

        for response in responses:
            self.assertEqual(
                response.status_code,
                404,
                response.data,
            )

        self.assertEqual(
            AuditEvent.objects.count(),
            audit_count,
        )

        self.assertEqual(
            Message.objects.filter(
                conversation_id=conversation_id
            ).count(),
            3,
        )


    def test_late_guardian_can_read_previous_history(self):
        """Una tutela nueva permite supervisar el historial previo."""

        conversation_id = self.resolve_adult_conversation(
            self.primary
        )

        self.send_message(
            conversation_id,
            self.child,
            "Mensaje anterior a la nueva tutela",
        )

        late_guardian = User.objects.create_adult(
            email="supervision.late@example.com",
            alias="supervision.late",
            password="SecurePassword123!",
        )

        FamilyMembership.objects.create(
            family=self.family,
            user=late_guardian,
        )

        GuardianRelationship.objects.create(
            family=self.family,
            guardian=late_guardian,
            child=self.child,
            role=GuardianRole.SECONDARY,
            created_by=self.primary,
        )

        self.auth(late_guardian)

        response = self.client.get(
            self.messages_url(conversation_id)
        )

        self.assertEqual(
            response.status_code,
            200,
            response.data,
        )

        self.assertEqual(
            [
                item["body"]
                for item in response.data["results"]
            ],
            ["Mensaje anterior a la nueva tutela"],
        )


    def test_inactive_child_cannot_be_supervised(self):
        """La supervisión exige una cuenta infantil activa."""

        conversation_id = self.resolve_adult_conversation(
            self.primary
        )

        self.child.is_active = False
        self.child.save(update_fields=["is_active"])

        self.auth(self.primary)

        response = self.client.get(
            self.messages_url(conversation_id)
        )

        self.assertEqual(
            response.status_code,
            404,
            response.data,
        )

        self.assertEqual(
            AuditEvent.objects.count(),
            0,
        )


    def test_conversation_cursor_from_another_child_is_rejected(self):
        """Un cursor firmado no puede reutilizarse para otro menor."""

        other_child = User.objects.create_child(
            alias="supervision.cursor.other",
        )

        FamilyMembership.objects.create(
            family=self.family,
            user=other_child,
        )

        GuardianRelationship.objects.create(
            family=self.family,
            guardian=self.primary,
            child=other_child,
            role=GuardianRole.PRIMARY,
            created_by=self.primary,
        )

        other_conversation = Conversation.objects.create(
            conversation_type=ConversationType.CHILD_ADULT,
            child=other_child,
            adult=self.primary,
        )

        foreign_cursor = encode_conversation_cursor(
            has_messages=False,
            sort_at=other_conversation.created_at,
            conversation_id=other_conversation.pk,
        )

        self.auth(self.primary)

        response = self.client.get(
            self.list_url(),
            {"cursor": foreign_cursor},
        )

        self.assertEqual(
            response.status_code,
            400,
            response.data,
        )

        self.assertEqual(
            AuditEvent.objects.count(),
            0,
        )