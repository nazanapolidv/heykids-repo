"""API ADD M4.5: solo activar en tests mediante feature flag explícita."""

import uuid
from unittest.mock import patch

from django.test import TransactionTestCase, override_settings
from rest_framework.test import APIClient

from modules.accounts.models import User
from modules.contacts.adult_models import (
    AdultContactApproval,
    AdultContactRelationship,
    AdultContactRequest,
)
from modules.contacts.api.throttling import ContactsRateThrottle
from modules.families.models import Family, FamilyMembership, GuardianRelationship, GuardianRole


@override_settings(M45_ADULT_ADMIN_API_ENABLED=True)
class AdultAdminAPITests(TransactionTestCase):
    def setUp(self):
        self.throttle_patch = patch.object(ContactsRateThrottle, "allow_request", return_value=True)
        self.throttle_patch.start()
        self.addCleanup(self.throttle_patch.stop)
        self.primary = User.objects.create_adult(
            email="m45.api.primary@example.com", alias="m45.api.primary", password="TestPassword123!"
        )
        self.secondary = User.objects.create_adult(
            email="m45.api.secondary@example.com", alias="m45.api.secondary", password="TestPassword123!"
        )
        self.invitee = User.objects.create_adult(
            email="m45.api.invitee@example.com", alias="m45.api.invitee", password="TestPassword123!"
        )
        self.outsider = User.objects.create_adult(
            email="m45.api.outsider@example.com", alias="m45.api.outsider", password="TestPassword123!"
        )
        self.child = User.objects.create_child(alias="m45.api.child")
        self.family = Family.objects.create(name="API family", created_by=self.primary)
        for member in (self.primary, self.secondary, self.child):
            FamilyMembership.objects.create(family=self.family, user=member)
        GuardianRelationship.objects.create(
            family=self.family, guardian=self.primary, child=self.child,
            role=GuardianRole.PRIMARY, created_by=self.primary,
        )
        GuardianRelationship.objects.create(
            family=self.family, guardian=self.secondary, child=self.child,
            role=GuardianRole.SECONDARY, created_by=self.primary,
        )
        self.client = APIClient()

    def as_user(self, user):
        self.client.force_authenticate(user=user)
        return self.client

    @property
    def create_url(self):
        return "/api/v1/contacts/adult/requests/"

    def create(self, operation_id=None):
        return self.as_user(self.primary).post(self.create_url, {
            "operation_id": str(operation_id or uuid.uuid4()),
            "family_id": str(self.family.pk), "child_id": str(self.child.pk),
            "adult_id": str(self.invitee.pk),
        }, format="json")

    def guardian_decide(self, request_id, user, decision="APPROVED", operation_id=None):
        return self.as_user(user).post(
            f"/api/v1/contacts/adult/requests/{request_id}/guardian-decision/",
            {"operation_id": str(operation_id or uuid.uuid4()), "decision": decision},
            format="json",
        )

    def invitation_decide(self, request_id, user, decision="ACCEPTED", operation_id=None):
        return self.as_user(user).post(
            f"/api/v1/contacts/adult/requests/{request_id}/invitation-decision/",
            {"operation_id": str(operation_id or uuid.uuid4()), "decision": decision},
            format="json",
        )

    def test_api_001_create_and_replay_only_once(self):
        op = uuid.uuid4()
        first = self.create(op)
        self.assertEqual(first.status_code, 201, first.data)
        again = self.create(op)
        self.assertEqual(again.status_code, 200, again.data)
        self.assertTrue(again.data["replayed"])
        self.assertEqual(first.data["id"], again.data["id"])
        self.assertEqual(AdultContactRequest.objects.count(), 1)

    def test_api_002_guardians_and_invitee_activate_once(self):
        request_id = self.create().data["id"]
        self.assertEqual(self.guardian_decide(request_id, self.primary).status_code, 200)
        self.assertEqual(self.invitation_decide(request_id, self.invitee).status_code, 200)
        self.assertEqual(AdultContactRequest.objects.get(pk=request_id).status, "PENDING")
        response = self.guardian_decide(request_id, self.secondary)
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data["status"], "APPROVED")
        self.assertEqual(AdultContactApproval.objects.filter(request_id=request_id).count(), 2)
        self.assertEqual(AdultContactRelationship.objects.filter(source_request_id=request_id).count(), 1)

    def test_api_003_outsider_cannot_decide_or_probe(self):
        request_id = self.create().data["id"]
        self.assertEqual(self.guardian_decide(request_id, self.outsider).status_code, 404)
        self.assertEqual(self.invitation_decide(request_id, self.outsider).status_code, 404)
        self.assertEqual(AdultContactApproval.objects.count(), 0)

    def test_api_004_invitee_rejection_is_terminal(self):
        request_id = self.create().data["id"]
        response = self.invitation_decide(request_id, self.invitee, "REJECTED")
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data["status"], "REJECTED")
        self.assertEqual(AdultContactRelationship.objects.count(), 0)

    def test_api_005_reject_unknown_parameters_and_child_actor(self):
        response = self.as_user(self.primary).post(self.create_url, {
            "operation_id": str(uuid.uuid4()), "family_id": str(self.family.pk),
            "child_id": str(self.child.pk), "adult_id": str(self.invitee.pk),
            "actor_id": str(self.primary.pk),
        }, format="json")
        self.assertEqual(response.status_code, 400)
        response = self.as_user(self.child).post(self.create_url, {}, format="json")
        self.assertEqual(response.status_code, 403)
        self.assertEqual(AdultContactRequest.objects.count(), 0)

    def test_api_006_wrong_uuid_reuse_is_conflict(self):
        op = uuid.uuid4()
        self.assertEqual(self.create(op).status_code, 201)
        response = self.as_user(self.primary).post(self.create_url, {
            "operation_id": str(op), "family_id": str(self.family.pk),
            "child_id": str(self.child.pk), "adult_id": str(self.outsider.pk),
        }, format="json")
        self.assertEqual(response.status_code, 409)
        self.assertEqual(AdultContactRequest.objects.count(), 1)


class AdultAdminAPIDisabledTests(TransactionTestCase):
    def test_api_007_disabled_by_default(self):
        with override_settings(M45_ADULT_ADMIN_API_ENABLED=False):
            response = APIClient().post("/api/v1/contacts/adult/requests/", {}, format="json")
            self.assertEqual(response.status_code, 404)
