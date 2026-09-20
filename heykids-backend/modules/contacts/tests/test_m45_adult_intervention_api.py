"""M4.5.18B: API de intervención; sin habilitación global del feature flag."""

import uuid
from unittest.mock import patch

from django.test import TransactionTestCase, override_settings
from rest_framework.test import APIClient

from modules.accounts.models import User
from modules.contacts.adult_models import (
    AdultCommunicationRestriction,
    AdultContactRelationship,
    AdultContactRequest,
    AdultContactSuspension,
)
from modules.contacts.api.throttling import ContactsRateThrottle
from modules.families.models import Family, FamilyMembership, GuardianRelationship, GuardianRole


@override_settings(M45_ADULT_ADMIN_API_ENABLED=True)
class AdultInterventionAPITests(TransactionTestCase):
    def setUp(self):
        throttle = patch.object(ContactsRateThrottle, "allow_request", return_value=True)
        throttle.start()
        self.addCleanup(throttle.stop)
        self.primary = User.objects.create_adult(
            email="m45.iapi.primary@example.com", alias="m45.iapi.primary",
            password="TestPassword123!",
        )
        self.secondary = User.objects.create_adult(
            email="m45.iapi.secondary@example.com", alias="m45.iapi.secondary",
            password="TestPassword123!",
        )
        self.adult = User.objects.create_adult(
            email="m45.iapi.adult@example.com", alias="m45.iapi.adult",
            password="TestPassword123!",
        )
        self.outsider = User.objects.create_adult(
            email="m45.iapi.outsider@example.com", alias="m45.iapi.outsider",
            password="TestPassword123!",
        )
        self.child = User.objects.create_child(alias="m45.iapi.child")
        self.family = Family.objects.create(name="M45 intervention API", created_by=self.primary)
        for user in (self.primary, self.secondary, self.child):
            FamilyMembership.objects.create(family=self.family, user=user)
        GuardianRelationship.objects.create(
            family=self.family, guardian=self.primary, child=self.child,
            role=GuardianRole.PRIMARY, created_by=self.primary,
        )
        GuardianRelationship.objects.create(
            family=self.family, guardian=self.secondary, child=self.child,
            role=GuardianRole.SECONDARY, created_by=self.primary,
        )
        self.client = APIClient()
        creation = self.post(
            self.primary,
            "/api/v1/contacts/adult/requests/",
            family_id=str(self.family.pk), child_id=str(self.child.pk),
            adult_id=str(self.adult.pk),
        )
        self.assertEqual(creation.status_code, 201, creation.data)
        request_id = creation.data["id"]
        for guardian in (self.primary, self.secondary):
            response = self.post(
                guardian,
                f"/api/v1/contacts/adult/requests/{request_id}/guardian-decision/",
                decision="APPROVED",
            )
            self.assertEqual(response.status_code, 200, response.data)
        accepted = self.post(
            self.adult,
            f"/api/v1/contacts/adult/requests/{request_id}/invitation-decision/",
            decision="ACCEPTED",
        )
        self.assertEqual(accepted.status_code, 200, accepted.data)
        self.rel = AdultContactRelationship.objects.get(source_request_id=request_id)

    def post(self, user, url, *, operation_id=None, **payload):
        self.client.force_authenticate(user=user)
        return self.client.post(
            url,
            {"operation_id": str(operation_id or uuid.uuid4()), **payload},
            format="json",
        )

    def rel_url(self, action):
        return f"/api/v1/contacts/adult/relationships/{self.rel.pk}/{action}/"

    @staticmethod
    def decision_url(request_id):
        return f"/api/v1/contacts/adult/requests/{request_id}/intervention-decision/"

    def test_int_api_001_suspend_and_same_uuid_replay(self):
        op = uuid.uuid4()
        first = self.post(self.primary, self.rel_url("suspend"), operation_id=op)
        self.assertEqual(first.status_code, 201, first.data)
        again = self.post(self.primary, self.rel_url("suspend"), operation_id=op)
        self.assertEqual(again.status_code, 200, again.data)
        self.assertTrue(again.data["replayed"])
        self.assertEqual(first.data["id"], again.data["id"])
        self.rel.refresh_from_db()
        self.assertEqual(self.rel.status, "SUSPENDED")
        self.assertEqual(AdultContactSuspension.objects.filter(relationship=self.rel).count(), 1)

    def test_int_api_002_revoke_suspends_immediately_then_bilateral(self):
        first = self.post(self.primary, self.rel_url("revoke"))
        self.assertEqual(first.status_code, 201, first.data)
        self.assertEqual(first.data["operation"], "REVOKE")
        self.rel.refresh_from_db()
        self.assertEqual(self.rel.status, "SUSPENDED")
        for guardian in (self.primary, self.secondary):
            response = self.post(
                guardian, self.decision_url(first.data["id"]), decision="APPROVED",
            )
            self.assertEqual(response.status_code, 200, response.data)
        self.rel.refresh_from_db()
        self.assertEqual(self.rel.status, "REVOKED")
        self.assertEqual(AdultContactRequest.objects.get(pk=first.data["id"]).status, "APPROVED")
        self.assertEqual(AdultCommunicationRestriction.objects.filter(
            child=self.child, adult=self.adult, resolved_at__isnull=True,
        ).count(), 1)

    def test_int_api_003_reactivate_bilaterally_and_reuse_relationship(self):
        suspended = self.post(self.secondary, self.rel_url("suspend"))
        self.assertEqual(suspended.status_code, 201, suspended.data)
        pending = self.post(self.primary, self.rel_url("reactivate"))
        self.assertEqual(pending.status_code, 201, pending.data)
        self.assertEqual(pending.data["operation"], "REACTIVATE")
        first = self.post(self.primary, self.decision_url(pending.data["id"]), decision="APPROVED")
        self.assertEqual(first.status_code, 200, first.data)
        self.rel.refresh_from_db()
        self.assertEqual(self.rel.status, "SUSPENDED")
        second = self.post(self.secondary, self.decision_url(pending.data["id"]), decision="APPROVED")
        self.assertEqual(second.status_code, 200, second.data)
        self.rel.refresh_from_db()
        self.assertEqual(self.rel.status, "ACTIVE")
        self.assertEqual(AdultContactRelationship.objects.filter(child=self.child, adult=self.adult).count(), 1)

    def test_int_api_004_outsider_cannot_probe_relationship_or_request(self):
        blocked = self.post(self.outsider, self.rel_url("suspend"))
        self.assertEqual(blocked.status_code, 404)
        pending = self.post(self.primary, self.rel_url("revoke"))
        self.assertEqual(pending.status_code, 201, pending.data)
        denied = self.post(self.outsider, self.decision_url(pending.data["id"]), decision="APPROVED")
        self.assertEqual(denied.status_code, 404)
        self.assertEqual(AdultCommunicationRestriction.objects.count(), 0)

    def test_int_api_005_new_suspension_invalidates_pending_reactivation(self):
        self.assertEqual(self.post(self.primary, self.rel_url("suspend")).status_code, 201)
        pending = self.post(self.primary, self.rel_url("reactivate"))
        self.assertEqual(pending.status_code, 201, pending.data)
        second = self.post(self.secondary, self.rel_url("suspend"))
        self.assertEqual(second.status_code, 201, second.data)
        self.assertEqual(AdultContactRequest.objects.get(pk=pending.data["id"]).status, "CANCELLED")
        rejected = self.post(self.primary, self.decision_url(pending.data["id"]), decision="APPROVED")
        self.assertEqual(rejected.status_code, 409, rejected.data)

    def test_int_api_006_child_and_invitee_cannot_mutate(self):
        for actor in (self.child, self.adult):
            response = self.post(actor, self.rel_url("suspend"))
            self.assertIn(response.status_code, (403, 404))
        self.assertEqual(self.rel.status, "ACTIVE")
        self.assertEqual(AdultContactSuspension.objects.count(), 0)

    def test_int_api_007_strict_input_and_conflicting_uuid(self):
        bad = self.post(self.primary, self.rel_url("suspend"), actor_id=str(self.primary.pk))
        self.assertEqual(bad.status_code, 400, bad.data)
        op = uuid.uuid4()
        first = self.post(self.primary, self.rel_url("suspend"), operation_id=op)
        self.assertEqual(first.status_code, 201, first.data)
        conflict = self.post(self.primary, self.rel_url("revoke"), operation_id=op)
        self.assertEqual(conflict.status_code, 409, conflict.data)
        self.assertEqual(AdultContactRequest.objects.filter(operation="REVOKE").count(), 0)


class AdultInterventionDisabledTests(TransactionTestCase):
    def test_int_api_008_endpoints_disabled_by_default(self):
        with override_settings(M45_ADULT_ADMIN_API_ENABLED=False):
            client = APIClient()
            for url in (
                f"/api/v1/contacts/adult/relationships/{uuid.uuid4()}/suspend/",
                f"/api/v1/contacts/adult/relationships/{uuid.uuid4()}/revoke/",
                f"/api/v1/contacts/adult/relationships/{uuid.uuid4()}/reactivate/",
                f"/api/v1/contacts/adult/requests/{uuid.uuid4()}/intervention-decision/",
            ):
                self.assertEqual(client.post(url, {}, format="json").status_code, 404)
