"""M8: validación HTTP real de la administración M4.5."""

import json
import uuid
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import (
    ProxyHandler,
    Request,
    build_opener,
)

from django.test import LiveServerTestCase, override_settings
from rest_framework_simplejwt.tokens import AccessToken

from modules.accounts.models import User
from modules.contacts.adult_models import (
    AdultContactRelationship,
)
from modules.contacts.api.throttling import ContactsRateThrottle
from modules.families.models import (
    Family,
    FamilyMembership,
    GuardianRelationship,
    GuardianRole,
)


@override_settings(
    M45_ADULT_ADMIN_API_ENABLED=True,
    M45_SUPERVISION_API_ENABLED=False,
)
class M45AdultAdminLiveHTTPTests(LiveServerTestCase):

    def setUp(self):
        self.primary = User.objects.create_adult(
            email="live.primary@example.com",
            alias="live.primary",
            password="TestPassword123!",
        )
        self.secondary = User.objects.create_adult(
            email="live.secondary@example.com",
            alias="live.secondary",
            password="TestPassword123!",
        )
        self.invitee = User.objects.create_adult(
            email="live.invitee@example.com",
            alias="live.invitee",
            password="TestPassword123!",
        )
        self.outsider = User.objects.create_adult(
            email="live.outsider@example.com",
            alias="live.outsider",
            password="TestPassword123!",
        )
        self.child = User.objects.create_child(
            alias="live.child",
        )

        self.family = Family.objects.create(
            name="M45 Live HTTP",
            created_by=self.primary,
        )

        for user in (
            self.primary,
            self.secondary,
            self.child,
        ):
            FamilyMembership.objects.create(
                family=self.family,
                user=user,
            )

        GuardianRelationship.objects.create(
            family=self.family,
            guardian=self.primary,
            child=self.child,
            role=GuardianRole.PRIMARY,
            created_by=self.primary,
        )

        GuardianRelationship.objects.create(
            family=self.family,
            guardian=self.secondary,
            child=self.child,
            role=GuardianRole.SECONDARY,
            created_by=self.primary,
        )

        # Aislamos el throttle para comprobar el contrato HTTP
        # y las reglas de autorización, no los límites de tráfico.
        throttle = patch.object(
            ContactsRateThrottle,
            "allow_request",
            return_value=True,
        )
        throttle.start()
        self.addCleanup(throttle.stop)

        self.opener = build_opener(ProxyHandler({}))

    @staticmethod
    def operation_id():
        return str(uuid.uuid4())

    @staticmethod
    def requests_url():
        return "/api/v1/contacts/adult/requests/"

    def http(self, method, path, user=None, payload=None):
        headers = {
            "Accept": "application/json",
        }

        if user is not None:
            token = str(AccessToken.for_user(user))
            headers["Authorization"] = f"Bearer {token}"

        data = None

        if payload is not None:
            headers["Content-Type"] = "application/json"
            data = json.dumps(payload).encode("utf-8")

        request = Request(
            f"{self.live_server_url}{path}",
            data=data,
            headers=headers,
            method=method,
        )

        try:
            with self.opener.open(
                request,
                timeout=15,
            ) as response:
                status_code = response.status
                raw = response.read()
        except HTTPError as exc:
            status_code = exc.code
            raw = exc.read()

        body = json.loads(raw.decode("utf-8")) if raw else {}

        return status_code, body

    def create_request(self):
        status_code, body = self.http(
            "POST",
            self.requests_url(),
            self.primary,
            {
                "operation_id": self.operation_id(),
                "family_id": str(self.family.pk),
                "child_id": str(self.child.pk),
                "adult_id": str(self.invitee.pk),
            },
        )

        self.assertEqual(status_code, 201, body)
        self.assertEqual(body["operation"], "ADD")

        return body["id"]

    def guardian_decision(self, request_id, user):
        return self.http(
            "POST",
            (
                f"/api/v1/contacts/adult/requests/"
                f"{request_id}/guardian-decision/"
            ),
            user,
            {
                "operation_id": self.operation_id(),
                "decision": "APPROVED",
            },
        )

    def activate_relationship(self):
        request_id = self.create_request()

        for guardian in (
            self.primary,
            self.secondary,
        ):
            status_code, body = self.guardian_decision(
                request_id,
                guardian,
            )
            self.assertEqual(status_code, 200, body)

        status_code, body = self.http(
            "POST",
            (
                f"/api/v1/contacts/adult/requests/"
                f"{request_id}/invitation-decision/"
            ),
            self.invitee,
            {
                "operation_id": self.operation_id(),
                "decision": "ACCEPTED",
            },
        )

        self.assertEqual(status_code, 200, body)
        self.assertEqual(body["status"], "APPROVED")

        relationship = AdultContactRelationship.objects.get(
            source_request_id=request_id,
        )

        self.assertEqual(relationship.status, "ACTIVE")

        return request_id, relationship

    def test_http_add_and_read_full_flow(self):
        request_id = self.create_request()

        invitation_url = (
            "/api/v1/contacts/adult/invitations/"
        )

        status_code, body = self.http(
            "GET",
            invitation_url,
            self.invitee,
        )

        self.assertEqual(status_code, 200, body)
        self.assertIn(
            request_id,
            [item["id"] for item in body["results"]],
        )

        requests_url = (
            f"/api/v1/contacts/adult/children/"
            f"{self.child.pk}/requests/"
        )

        status_code, body = self.http(
            "GET",
            requests_url,
            self.primary,
        )

        self.assertEqual(status_code, 200, body)
        self.assertIn(
            request_id,
            [item["id"] for item in body["results"]],
        )

        for guardian in (
            self.primary,
            self.secondary,
        ):
            status_code, body = self.guardian_decision(
                request_id,
                guardian,
            )
            self.assertEqual(status_code, 200, body)

        status_code, body = self.http(
            "POST",
            (
                f"/api/v1/contacts/adult/requests/"
                f"{request_id}/invitation-decision/"
            ),
            self.invitee,
            {
                "operation_id": self.operation_id(),
                "decision": "ACCEPTED",
            },
        )

        self.assertEqual(status_code, 200, body)
        self.assertEqual(body["status"], "APPROVED")

        relationships_url = (
            f"/api/v1/contacts/adult/children/"
            f"{self.child.pk}/relationships/"
        )

        status_code, body = self.http(
            "GET",
            relationships_url,
            self.secondary,
        )

        self.assertEqual(status_code, 200, body)

        relationships = body["results"]

        self.assertEqual(len(relationships), 1)
        self.assertEqual(
            relationships[0]["status"],
            "ACTIVE",
        )
        self.assertEqual(
            relationships[0]["adult_id"],
            str(self.invitee.pk),
        )

    def test_http_revoke_suspends_immediately(self):
        _, relationship = self.activate_relationship()

        revoke_url = (
            f"/api/v1/contacts/adult/relationships/"
            f"{relationship.pk}/revoke/"
        )

        status_code, body = self.http(
            "POST",
            revoke_url,
            self.primary,
            {
                "operation_id": self.operation_id(),
            },
        )

        self.assertEqual(status_code, 201, body)
        self.assertEqual(body["operation"], "REVOKE")

        relationship.refresh_from_db()

        self.assertEqual(
            relationship.status,
            "SUSPENDED",
        )

        decision_url = (
            f"/api/v1/contacts/adult/requests/"
            f"{body['id']}/intervention-decision/"
        )

        status_code, decision = self.http(
            "POST",
            decision_url,
            self.secondary,
            {
                "operation_id": self.operation_id(),
                "decision": "APPROVED",
            },
        )

        self.assertEqual(status_code, 200, decision)

        # Una sola aprobación no completa la revocación.
        relationship.refresh_from_db()
        self.assertEqual(relationship.status, "SUSPENDED")

        # El tutor primario debe aprobar también.
        status_code, decision = self.http(
            "POST",
            decision_url,
            self.primary,
            {
                "operation_id": self.operation_id(),
                "decision": "APPROVED",
            },
        )

        self.assertEqual(status_code, 200, decision)

        # La decisión bilateral completa la revocación.
        relationship.refresh_from_db()
        self.assertEqual(relationship.status, "REVOKED")

    def test_http_authentication_and_scope(self):
        scoped_url = (
            f"/api/v1/contacts/adult/children/"
            f"{self.child.pk}/requests/"
        )

        anonymous_status, _ = self.http(
            "GET",
            scoped_url,
        )
        self.assertEqual(anonymous_status, 401)

        outsider_status, _ = self.http(
            "GET",
            scoped_url,
            self.outsider,
        )
        self.assertEqual(outsider_status, 404)

        child_status, _ = self.http(
            "GET",
            scoped_url,
            self.child,
        )
        self.assertEqual(child_status, 403)

    @override_settings(M45_ADULT_ADMIN_API_ENABLED=False)
    def test_http_flag_off_hides_admin_routes(self):
        for user in (None, self.primary):
            status_code, _ = self.http(
                "GET",
                (
                    "/api/v1/contacts/adult/"
                    "invitations/"
                ),
                user,
            )

            self.assertEqual(status_code, 404)
