"""M7.3: contrato HTTP, identidad y aislamiento de alertas."""

import uuid

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import AccessToken

from modules.accounts.models import User
from modules.contacts.models import (
    ContactApproval,
    ContactApprovalDecision,
    ContactRelationship,
)
from modules.contacts.services import (
    create_contact_request_by_alias,
    decide_contact_request,
)
from modules.alerts.materialization_services import (
    materialize_alerts_for_decision,
)
from modules.alerts.models import Alert, AlertRecipient
from modules.alerts.recipient_services import select_alert_recipients
from modules.families.models import (
    FamilyMembership,
    GuardianRelationship,
    GuardianRole,
    RelationshipStatus,
)
from modules.messaging.crypto import EnvKeyProvider
from modules.messaging.services import resolve_conversation, send_message
from modules.messaging.tests.test_m5_child_adult_moderation import (
    ChildAdultModerationFixtureMixin,
)
from modules.messaging.tests.test_m5_child_child_moderation import (
    ChildChildModerationFixtureMixin,
)
from modules.moderation.models import ModerationDecision


PRIORITY_TEXT = "Me dijo: te voy a matar"


class AlertAPITests(ChildChildModerationFixtureMixin, TestCase):
    fixture_prefix = "m7.api"

    def setUp(self):
        self.client = APIClient()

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

        materialize_alerts_for_decision(decision_id=decision.pk)

        self.alert = (
            Alert.objects.filter(trigger_decision=decision)
            .order_by("pk")
            .first()
        )
        self.assertIsNotNone(self.alert)

        selection = select_alert_recipients(
            alert_id=self.alert.pk
        )
        self.assertEqual(selection.created, 2)

        if self.alert.subject_child_id == self.child_a.pk:
            self.guardian = self.primary_a
            self.outsider = self.primary_b
        else:
            self.guardian = self.primary_b
            self.outsider = self.primary_a

        self.list_url = reverse("alerts:alert-list")
        self.detail_url = reverse(
            "alerts:alert-detail",
            kwargs={"alert_id": self.alert.pk},
        )
        self.read_url = reverse(
            "alerts:alert-read",
            kwargs={"alert_id": self.alert.pk},
        )

    def _authenticate(self, user=None):
        self.client.force_authenticate(
            user=user if user is not None else self.guardian
        )

    def test_authorized_http_summary_includes_conversation_id(self):
        """Listado, detalle y lectura exponen contexto sin evidencia."""
        self._authenticate()

        expected_conversation_id = str(
            self.alert.trigger_decision.conversation_id
        )

        expected_fields = {
            "alert_id",
            "subject_child_id",
            "conversation_id",
            "event_at",
            "granted_at",
            "read_at",
        }

        # GET listado.
        list_response = self.client.get(self.list_url)
        self.assertEqual(list_response.status_code, 200)
        self.assertEqual(
            len(list_response.data["results"]),
            1,
        )

        listed = list_response.data["results"][0]

        self.assertEqual(
            listed["conversation_id"],
            expected_conversation_id,
        )
        self.assertEqual(set(listed), expected_fields)

        # GET detalle.
        detail_response = self.client.get(self.detail_url)
        self.assertEqual(detail_response.status_code, 200)

        self.assertEqual(
            detail_response.data["conversation_id"],
            expected_conversation_id,
        )
        self.assertEqual(
            set(detail_response.data),
            expected_fields,
        )

        # POST marcar como leída.
        read_response = self.client.post(self.read_url)
        self.assertEqual(read_response.status_code, 200)

        self.assertEqual(
            read_response.data["conversation_id"],
            expected_conversation_id,
        )
        self.assertEqual(
            set(read_response.data),
            expected_fields,
        )

    def test_guardian_lists_own_alerts_without_plaintext(self):
        self._authenticate()

        response = self.client.get(self.list_url)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data["results"]), 1)
        self.assertEqual(
            response.data["results"][0]["alert_id"],
            str(self.alert.pk),
        )
        self.assertIsNone(response.data["next_offset"])
        self.assertNotIn(
            PRIORITY_TEXT,
            response.content.decode(),
        )
        self.assertIn(
            "no-store",
            response["Cache-Control"],
        )

    def test_m8_filter_matching_child(self):
        """El tutor recibe la alerta correspondiente al menor."""
        self._authenticate()

        response = self.client.get(
            self.list_url,
            {"subject_child_id": str(self.alert.subject_child_id)},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            [item["alert_id"] for item in response.data["results"]],
            [str(self.alert.pk)],
        )
        self.assertIsNone(response.data["next_offset"])

    def test_m8_filter_different_child(self):
        """El filtro no devuelve alertas de otro menor."""
        self._authenticate()

        other_child_id = (
            self.child_b.pk
            if self.alert.subject_child_id == self.child_a.pk
            else self.child_a.pk
        )

        response = self.client.get(
            self.list_url,
            {"subject_child_id": str(other_child_id)},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["results"], [])
        self.assertIsNone(response.data["next_offset"])

    def test_m8_filter_invalid_uuid(self):
        """El contrato HTTP rechaza identificadores malformados."""
        self._authenticate()

        response = self.client.get(
            self.list_url,
            {"subject_child_id": "not-a-valid-uuid"},
        )

        self.assertEqual(response.status_code, 400)

    def test_guardian_reads_authorized_detail(self):
        self._authenticate()

        response = self.client.get(self.detail_url)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.data["alert_id"],
            str(self.alert.pk),
        )
        self.assertIsNone(response.data["read_at"])
        self.assertNotIn(
            PRIORITY_TEXT,
            response.content.decode(),
        )

    def test_other_family_cannot_list_alert(self):
        self._authenticate(self.outsider)

        response = self.client.get(self.list_url)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["results"], [])

    def test_other_family_cannot_access_detail(self):
        self._authenticate(self.outsider)

        response = self.client.get(self.detail_url)

        self.assertEqual(response.status_code, 404)
        self.assertIn("no-store", response["Cache-Control"])

    def test_child_is_denied(self):
        self._authenticate(self.child_a)

        response = self.client.get(self.list_url)

        self.assertEqual(response.status_code, 403)

    def test_anonymous_request_is_denied(self):
        response = self.client.get(self.list_url)

        self.assertEqual(response.status_code, 401)

    def test_mark_read_is_idempotent(self):
        self._authenticate()

        first = self.client.post(
            self.read_url,
            data={},
            format="json",
        )
        second = self.client.post(
            self.read_url,
            data={},
            format="json",
        )

        self.assertEqual(first.status_code, 200)
        self.assertEqual(second.status_code, 200)
        self.assertIsNotNone(first.data["read_at"])
        self.assertEqual(
            first.data["read_at"],
            second.data["read_at"],
        )

        grant = AlertRecipient.objects.get(
            alert=self.alert,
            recipient=self.guardian,
        )
        self.assertIsNotNone(grant.read_at)

    def test_revoked_guardian_cannot_read_or_mark_read(self):
        self._authenticate()

        grant = AlertRecipient.objects.get(
            alert=self.alert,
            recipient=self.guardian,
        )
        relationship = grant.audience_candidate.guardian_relationship

        GuardianRelationship.objects.filter(
            pk=relationship.pk,
        ).update(
            status=RelationshipStatus.REVOKED,
            revoked_at=timezone.now(),
            revoked_by=self.guardian,
        )

        detail = self.client.get(self.detail_url)
        marked = self.client.post(
            self.read_url,
            data={},
            format="json",
        )

        self.assertEqual(detail.status_code, 404)
        self.assertEqual(marked.status_code, 404)

        grant.refresh_from_db()
        self.assertIsNone(grant.read_at)

    def test_read_rejects_caller_supplied_guardian(self):
        self._authenticate()

        response = self.client.post(
            self.read_url,
            data={"guardian_id": str(self.outsider.pk)},
            format="json",
        )

        self.assertEqual(response.status_code, 400)

    def test_invalid_pagination_is_rejected(self):
        self._authenticate()

        response = self.client.get(
            self.list_url,
            {"limit": 1000},
        )

        self.assertEqual(response.status_code, 400)


    def test_jwt_guardian_can_use_all_endpoints(self):
        self.client.credentials(
            HTTP_AUTHORIZATION=(
                f"Bearer {AccessToken.for_user(self.guardian)}"
            )
        )

        listing = self.client.get(self.list_url)
        detail = self.client.get(self.detail_url)
        marked = self.client.post(
            self.read_url, data={}, format="json"
        )

        self.assertEqual(listing.status_code, 200)
        self.assertEqual(detail.status_code, 200)
        self.assertEqual(marked.status_code, 200)

        self.assertEqual(len(listing.data["results"]), 1)
        self.assertEqual(
            detail.data["alert_id"], str(self.alert.pk)
        )
        self.assertIsNotNone(marked.data["read_at"])

        for response in (listing, detail, marked):
            self.assertIn("no-store", response["Cache-Control"])
            self.assertNotIn(
                PRIORITY_TEXT, response.content.decode()
            )

    def test_jwt_other_family_cannot_access_alert(self):
        self.client.credentials(
            HTTP_AUTHORIZATION=(
                f"Bearer {AccessToken.for_user(self.outsider)}"
            )
        )

        listing = self.client.get(self.list_url)
        detail = self.client.get(self.detail_url)
        marked = self.client.post(
            self.read_url, data={}, format="json"
        )

        self.assertEqual(listing.status_code, 200)
        self.assertEqual(listing.data["results"], [])
        self.assertEqual(detail.status_code, 404)
        self.assertEqual(marked.status_code, 404)

    def test_jwt_child_cannot_access_alerts(self):
        self.client.credentials(
            HTTP_AUTHORIZATION=(
                f"Bearer {AccessToken.for_user(self.child_a)}"
            )
        )

        listing = self.client.get(self.list_url)
        detail = self.client.get(self.detail_url)
        marked = self.client.post(
            self.read_url, data={}, format="json"
        )

        self.assertEqual(listing.status_code, 403)
        self.assertEqual(detail.status_code, 403)
        self.assertEqual(marked.status_code, 403)

    def test_jwt_inactive_guardian_is_rejected(self):
        token = AccessToken.for_user(self.guardian)

        User.objects.filter(
            pk=self.guardian.pk
        ).update(is_active=False)

        self.client.credentials(
            HTTP_AUTHORIZATION=f"Bearer {token}"
        )

        response = self.client.get(self.list_url)
        self.assertEqual(response.status_code, 401)

    def test_invalid_jwt_is_rejected(self):
        self.client.credentials(
            HTTP_AUTHORIZATION="Bearer invalid-token"
        )

        response = self.client.get(self.list_url)
        self.assertEqual(response.status_code, 401)

    def test_jwt_issued_before_revocation_loses_access(self):
        token = AccessToken.for_user(self.guardian)

        grant = AlertRecipient.objects.get(
            alert=self.alert,
            recipient=self.guardian,
        )
        relationship = grant.audience_candidate.guardian_relationship

        GuardianRelationship.objects.filter(
            pk=relationship.pk
        ).update(
            status=RelationshipStatus.REVOKED,
            revoked_at=timezone.now(),
            revoked_by=self.guardian,
        )

        self.client.credentials(
            HTTP_AUTHORIZATION=f"Bearer {token}"
        )

        listing = self.client.get(self.list_url)
        detail = self.client.get(self.detail_url)
        marked = self.client.post(
            self.read_url, data={}, format="json"
        )

        self.assertEqual(listing.status_code, 200)
        self.assertEqual(listing.data["results"], [])
        self.assertEqual(detail.status_code, 404)
        self.assertEqual(marked.status_code, 404)

        grant.refresh_from_db()
        self.assertIsNone(grant.read_at)


    def _create_additional_alert(self):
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

        alert = Alert.objects.get(
            trigger_decision=decision,
            subject_child_id=self.alert.subject_child_id,
        )

        selection = select_alert_recipients(
            alert_id=alert.pk
        )

        self.assertIn(
            self.guardian.pk,
            selection.active_recipient_ids,
        )

        return alert

    def test_m8_filter_pagination_skips_revoked_grant(self):
        """El offset excluye concesiones revocadas."""
        middle_alert = self._create_additional_alert()
        newest_alert = self._create_additional_alert()

        AlertRecipient.objects.filter(
            alert=middle_alert,
            recipient=self.guardian,
        ).update(
            access_revoked_at=timezone.now(),
        )

        self._authenticate()

        query = {
            "subject_child_id": str(self.alert.subject_child_id),
            "limit": 1,
        }

        first = self.client.get(
            self.list_url,
            {**query, "offset": 0},
        )

        self.assertEqual(first.status_code, 200)
        self.assertEqual(
            [item["alert_id"] for item in first.data["results"]],
            [str(newest_alert.pk)],
        )
        self.assertEqual(first.data["next_offset"], 1)

        second = self.client.get(
            self.list_url,
            {**query, "offset": 1},
        )

        self.assertEqual(second.status_code, 200)
        self.assertEqual(
            [item["alert_id"] for item in second.data["results"]],
            [str(self.alert.pk)],
        )
        self.assertIsNone(second.data["next_offset"])

    def test_m8_filter_revoked_guardian_loses_access(self):
        """Revocar la tutela impide consultar alertas filtradas."""
        grant = AlertRecipient.objects.get(
            alert=self.alert,
            recipient=self.guardian,
        )

        relationship = grant.audience_candidate.guardian_relationship

        GuardianRelationship.objects.filter(
            pk=relationship.pk,
        ).update(
            status=RelationshipStatus.REVOKED,
            revoked_at=timezone.now(),
            revoked_by=self.guardian,
        )

        self._authenticate()

        response = self.client.get(
            self.list_url,
            {"subject_child_id": str(self.alert.subject_child_id)},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["results"], [])
        self.assertIsNone(response.data["next_offset"])

    def test_m8_filter_preserves_unfiltered_listing(self):
        """La API M7 conserva su funcionamiento sin filtro."""
        additional_alert = self._create_additional_alert()

        self._authenticate()

        response = self.client.get(self.list_url)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            [item["alert_id"] for item in response.data["results"]],
            [str(additional_alert.pk), str(self.alert.pk)],
        )
        self.assertIsNone(response.data["next_offset"])

    def test_m8_filter_unknown_child_returns_empty(self):
        """Un UUID desconocido no revela recursos."""
        self._authenticate()

        response = self.client.get(
            self.list_url,
            {"subject_child_id": str(uuid.uuid4())},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["results"], [])
        self.assertIsNone(response.data["next_offset"])

    def test_m8_filter_two_children_interleaved_alerts(self):
        """Un tutor puede paginar por menor sin mezclar alertas."""
        self._authenticate()

        if self.alert.subject_child_id == self.child_a.pk:
            family = self.family_a
            counterpart = self.child_b
            counterpart_guardian = self.primary_b
        else:
            family = self.family_b
            counterpart = self.child_a
            counterpart_guardian = self.primary_a

        # Segundo menor, incorporado a la misma familia del tutor.
        second_child = User.objects.create_child(
            alias=f"m8.extra.{uuid.uuid4().hex[:12]}",
        )

        FamilyMembership.objects.create(
            family=family,
            user=second_child,
        )

        GuardianRelationship.objects.create(
            family=family,
            guardian=self.guardian,
            child=second_child,
            role=GuardianRole.PRIMARY,
            created_by=self.guardian,
        )

        # M4.5 exige PRIMARY y SECONDARY vigentes para
        # habilitar comunicación CHILD_CHILD.
        secondary_guardian = (
            self.secondary_a
            if family.pk == self.family_a.pk
            else self.secondary_b
        )

        self.assertNotEqual(
            secondary_guardian.pk,
            self.guardian.pk,
        )

        GuardianRelationship.objects.create(
            family=family,
            guardian=secondary_guardian,
            child=second_child,
            role=GuardianRole.SECONDARY,
            created_by=self.guardian,
        )

        # Contacto con un menor de la otra familia.
        request = create_contact_request_by_alias(
            requester=second_child,
            alias=counterpart.alias,
        )

        for child, guardian in (
            (second_child, self.guardian),
            (counterpart, counterpart_guardian),
        ):
            approval = ContactApproval.objects.get(
                contact_request=request,
                child=child,
            )

            decide_contact_request(
                guardian=guardian,
                approval_id=approval.pk,
                decision=ContactApprovalDecision.APPROVED,
            )

        relationship = ContactRelationship.objects.get(
            source_request=request,
        )

        conversation = resolve_conversation(
            child=second_child,
            relationship_id=relationship.pk,
        ).conversation

        # Orden de eventos: menor 1, menor 2, menor 1.
        first_extra = self._create_additional_alert()

        sent = send_message(
            conversation_id=conversation.pk,
            sender=second_child,
            body=PRIORITY_TEXT,
            client_message_id=uuid.uuid4(),
            key_provider=EnvKeyProvider(),
        )

        decision = ModerationDecision.objects.get(
            message=sent.message,
        )

        materialize_alerts_for_decision(
            decision_id=decision.pk,
        )

        second_alert = Alert.objects.get(
            trigger_decision=decision,
            subject_child_id=second_child.pk,
        )

        selection = select_alert_recipients(
            alert_id=second_alert.pk,
        )

        self.assertIn(
            self.guardian.pk,
            selection.active_recipient_ids,
        )

        newest = self._create_additional_alert()

        def alert_ids(response):
            self.assertEqual(response.status_code, 200)
            return [
                item["alert_id"]
                for item in response.data["results"]
            ]

        # Sin filtro: el tutor ve las cuatro alertas.
        general = self.client.get(self.list_url)

        self.assertEqual(
            alert_ids(general),
            [
                str(newest.pk),
                str(second_alert.pk),
                str(first_extra.pk),
                str(self.alert.pk),
            ],
        )

        # Menor 2: únicamente su alerta.
        second_listing = self.client.get(
            self.list_url,
            {"subject_child_id": str(second_child.pk)},
        )

        self.assertEqual(
            alert_ids(second_listing),
            [str(second_alert.pk)],
        )
        self.assertIsNone(second_listing.data["next_offset"])

        # Menor 1: paginación independiente.
        query = {
            "subject_child_id": str(self.alert.subject_child_id),
            "limit": 2,
        }

        first_page = self.client.get(
            self.list_url,
            {**query, "offset": 0},
        )

        self.assertEqual(
            alert_ids(first_page),
            [str(newest.pk), str(first_extra.pk)],
        )
        self.assertEqual(first_page.data["next_offset"], 2)

        second_page = self.client.get(
            self.list_url,
            {**query, "offset": 2},
        )

        self.assertEqual(
            alert_ids(second_page),
            [str(self.alert.pk)],
        )
        self.assertIsNone(second_page.data["next_offset"])

    def test_pagination_does_not_reveal_revoked_grant(self):
        newer_alert = self._create_additional_alert()

        # El grant antiguo deja de ser accesible.
        AlertRecipient.objects.filter(
            alert=self.alert,
            recipient=self.guardian,
        ).update(
            access_revoked_at=timezone.now()
        )

        self._authenticate()

        response = self.client.get(
            self.list_url,
            {"limit": 1, "offset": 0},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            [
                item["alert_id"]
                for item in response.data["results"]
            ],
            [str(newer_alert.pk)],
        )

        # No hay otra alerta AUTORIZADA.
        self.assertIsNone(
            response.data["next_offset"]
        )

        second_page = self.client.get(
            self.list_url,
            {"limit": 1, "offset": 1},
        )

        self.assertEqual(second_page.status_code, 200)
        self.assertEqual(
            second_page.data["results"],
            [],
        )
        self.assertIsNone(
            second_page.data["next_offset"]
        )

    def test_pagination_skips_inaccessible_grant_between_pages(self):
        middle_alert = self._create_additional_alert()
        newest_alert = self._create_additional_alert()

        # La alerta intermedia no debe contar para el offset.
        AlertRecipient.objects.filter(
            alert=middle_alert,
            recipient=self.guardian,
        ).update(
            access_revoked_at=timezone.now()
        )

        self._authenticate()

        first = self.client.get(
            self.list_url,
            {"limit": 1, "offset": 0},
        )

        self.assertEqual(first.status_code, 200)
        self.assertEqual(
            [
                item["alert_id"]
                for item in first.data["results"]
            ],
            [str(newest_alert.pk)],
        )
        self.assertEqual(
            first.data["next_offset"],
            1,
        )

        second = self.client.get(
            self.list_url,
            {"limit": 1, "offset": 1},
        )

        self.assertEqual(second.status_code, 200)
        self.assertEqual(
            [
                item["alert_id"]
                for item in second.data["results"]
            ],
            [str(self.alert.pk)],
        )
        self.assertIsNone(
            second.data["next_offset"]
        )



class AlertR04ChildAdultAPITests(
    ChildAdultModerationFixtureMixin,
    TestCase,
):
    """R-04: el tutor participante también recibe y consulta alertas."""

    def setUp(self):
        self.create_fixture(
            prefix=f"m7.r04.http.{uuid.uuid4().hex[:8]}"
        )
        self.double_guardianship()
        self.client = APIClient()

        conversation = self.resolve_guardian_conversation()

        sent = self.send(
            conversation,
            sender=self.child,
            body=PRIORITY_TEXT,
            client_message_id=uuid.uuid4(),
        )

        decision = ModerationDecision.objects.get(
            message=sent.message
        )

        materialize_alerts_for_decision(
            decision_id=decision.pk
        )

        self.alert = Alert.objects.get(
            trigger_decision=decision,
            subject_child=self.child,
        )

        selection = select_alert_recipients(
            alert_id=self.alert.pk
        )

        self.assertIn(
            conversation.adult_id,
            selection.active_recipient_ids,
        )

        self.guardian = User.objects.get(
            pk=conversation.adult_id
        )

        self.client.credentials(
            HTTP_AUTHORIZATION=(
                f"Bearer {AccessToken.for_user(self.guardian)}"
            )
        )

        self.detail_url = reverse(
            "alerts:alert-detail",
            kwargs={"alert_id": self.alert.pk},
        )
        self.read_url = reverse(
            "alerts:alert-read",
            kwargs={"alert_id": self.alert.pk},
        )

    def test_r04_counterparty_can_list_read_and_mark(self):
        listing = self.client.get(
            reverse("alerts:alert-list")
        )
        detail = self.client.get(self.detail_url)
        marked = self.client.post(
            self.read_url, data={}, format="json"
        )

        self.assertEqual(listing.status_code, 200)
        self.assertEqual(detail.status_code, 200)
        self.assertEqual(marked.status_code, 200)

        self.assertEqual(
            detail.data["alert_id"],
            str(self.alert.pk),
        )
        self.assertIsNotNone(marked.data["read_at"])

        for response in (listing, detail, marked):
            self.assertNotIn(
                PRIORITY_TEXT,
                response.content.decode(),
            )

    def test_r04_counterparty_loses_access_after_revocation(self):
        grant = AlertRecipient.objects.get(
            alert=self.alert,
            recipient=self.guardian,
        )

        relationship_id = (
            grant.audience_candidate.guardian_relationship_id
        )

        GuardianRelationship.objects.filter(
            pk=relationship_id
        ).update(
            status=RelationshipStatus.REVOKED,
            revoked_at=timezone.now(),
            revoked_by=self.guardian,
        )

        listing = self.client.get(
            reverse("alerts:alert-list")
        )
        detail = self.client.get(self.detail_url)
        marked = self.client.post(
            self.read_url, data={}, format="json"
        )

        self.assertEqual(listing.status_code, 200)
        self.assertEqual(listing.data["results"], [])
        self.assertEqual(detail.status_code, 404)
        self.assertEqual(marked.status_code, 404)

        grant.refresh_from_db()
        self.assertIsNone(grant.read_at)
