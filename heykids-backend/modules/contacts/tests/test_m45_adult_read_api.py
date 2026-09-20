"""M4.5.18D: consultas administrativas y aislamiento por menor/familia."""

import uuid
from unittest.mock import patch

from django.test import TransactionTestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from modules.accounts.models import User
from modules.contacts.adult_models import AdultContactRelationship, AdultContactRequest
from modules.contacts.api.throttling import ContactsRateThrottle
from modules.families.models import (
    Family, FamilyMembership, GuardianRelationship, GuardianRole,
    RelationshipStatus,
)


@override_settings(M45_ADULT_ADMIN_API_ENABLED=True)
class AdultReadAPITests(TransactionTestCase):
    def setUp(self):
        throttle = patch.object(ContactsRateThrottle, "allow_request", return_value=True)
        throttle.start()
        self.addCleanup(throttle.stop)
        self.primary = User.objects.create_adult(
            email="m45.read.primary@example.com", alias="m45.read.primary",
            password="TestPassword123!",
        )
        self.secondary = User.objects.create_adult(
            email="m45.read.secondary@example.com", alias="m45.read.secondary",
            password="TestPassword123!",
        )
        self.invitee = User.objects.create_adult(
            email="m45.read.invitee@example.com", alias="m45.read.invitee",
            password="TestPassword123!",
        )
        self.outsider = User.objects.create_adult(
            email="m45.read.outsider@example.com", alias="m45.read.outsider",
            password="TestPassword123!",
        )
        self.child = User.objects.create_child(alias="m45.read.child")
        self.family = Family.objects.create(name="M45 read family", created_by=self.primary)
        for user in (self.primary, self.secondary, self.child):
            FamilyMembership.objects.create(family=self.family, user=user)
        self.primary_rel = GuardianRelationship.objects.create(
            family=self.family, guardian=self.primary, child=self.child,
            role=GuardianRole.PRIMARY, created_by=self.primary,
        )
        GuardianRelationship.objects.create(
            family=self.family, guardian=self.secondary, child=self.child,
            role=GuardianRole.SECONDARY, created_by=self.primary,
        )
        self.client = APIClient()

    def get_as(self, user, url):
        self.client.force_authenticate(user=user)
        return self.client.get(url)

    def post_as(self, user, url, data):
        self.client.force_authenticate(user=user)
        return self.client.post(url, data, format="json")

    def create_request(self, adult=None):
        response = self.post_as(self.primary, "/api/v1/contacts/adult/requests/", {
            "operation_id": str(uuid.uuid4()),
            "family_id": str(self.family.pk),
            "child_id": str(self.child.pk),
            "adult_id": str((adult or self.invitee).pk),
        })
        self.assertEqual(response.status_code, 201, response.data)
        return response.data["id"]

    @property
    def requests_url(self):
        return f"/api/v1/contacts/adult/children/{self.child.pk}/requests/"

    @property
    def relationships_url(self):
        return f"/api/v1/contacts/adult/children/{self.child.pk}/relationships/"

    def test_read_001_both_current_guardians_see_only_child_requests(self):
        request_id = self.create_request()
        for guardian in (self.primary, self.secondary):
            response = self.get_as(guardian, self.requests_url)
            self.assertEqual(response.status_code, 200, response.data)
            self.assertEqual(response.data["count"], 1)
            self.assertEqual(response.data["results"][0]["id"], request_id)
            self.assertEqual(response.data["results"][0]["adult_id"], str(self.invitee.pk))
            self.assertNotIn("email", response.data["results"][0])
            self.assertEqual(response["Cache-Control"], "no-store, no-cache, max-age=0")

    def test_read_002_non_guardian_and_child_cannot_probe_history(self):
        request_id = self.create_request()
        for actor in (self.outsider, self.invitee):
            self.assertEqual(self.get_as(actor, self.requests_url).status_code, 404)
            self.assertEqual(self.get_as(actor, self.relationships_url).status_code, 404)
        self.assertEqual(self.get_as(self.child, self.requests_url).status_code, 403)
        self.assertEqual(self.get_as(self.outsider, f"/api/v1/contacts/adult/requests/{request_id}/").status_code, 404)

    def test_read_003_invitee_only_sees_own_pending_add_without_family_data(self):
        own_id = self.create_request()
        other_id = self.create_request(self.outsider)
        response = self.get_as(self.invitee, "/api/v1/contacts/adult/invitations/")
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual([item["id"] for item in response.data["results"]], [own_id])
        self.assertNotIn("family_id", response.data["results"][0])
        self.assertNotIn("adult_id", response.data["results"][0])
        self.assertEqual(self.get_as(self.invitee, f"/api/v1/contacts/adult/requests/{other_id}/").status_code, 404)

    def test_read_004_invitee_detail_is_minimal_guardian_detail_has_scope(self):
        request_id = self.create_request()
        url = f"/api/v1/contacts/adult/requests/{request_id}/"
        invitee_view = self.get_as(self.invitee, url)
        self.assertEqual(invitee_view.status_code, 200, invitee_view.data)
        self.assertEqual(invitee_view.data["child_alias"], self.child.alias)
        self.assertNotIn("family_id", invitee_view.data)
        self.assertNotIn("adult_alias", invitee_view.data)
        guardian_view = self.get_as(self.secondary, url)
        self.assertEqual(guardian_view.status_code, 200, guardian_view.data)
        self.assertEqual(guardian_view.data["family_id"], str(self.family.pk))

    def test_read_005_revoked_guardian_immediately_loses_request_and_relationship_access(self):
        request_id = self.create_request()
        self.primary_rel.status = RelationshipStatus.REVOKED
        self.primary_rel.revoked_by = self.secondary
        self.primary_rel.revoked_at = timezone.now()
        self.primary_rel.save(update_fields=["status", "revoked_by", "revoked_at"])
        for url in (self.requests_url, self.relationships_url,
                    f"/api/v1/contacts/adult/requests/{request_id}/"):
            self.assertEqual(self.get_as(self.primary, url).status_code, 404)
        self.assertEqual(self.get_as(self.secondary, self.requests_url).status_code, 200)

    def test_read_006_relationship_list_includes_active_relationship(self):
        request_id = self.create_request()
        for guardian in (self.primary, self.secondary):
            response = self.post_as(guardian,
                f"/api/v1/contacts/adult/requests/{request_id}/guardian-decision/",
                {"operation_id": str(uuid.uuid4()), "decision": "APPROVED"})
            self.assertEqual(response.status_code, 200, response.data)
        accepted = self.post_as(self.invitee,
            f"/api/v1/contacts/adult/requests/{request_id}/invitation-decision/",
            {"operation_id": str(uuid.uuid4()), "decision": "ACCEPTED"})
        self.assertEqual(accepted.status_code, 200, accepted.data)
        rel = AdultContactRelationship.objects.get(source_request_id=request_id)
        response = self.get_as(self.secondary, self.relationships_url)
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data["results"][0]["id"], str(rel.pk))
        self.assertEqual(response.data["results"][0]["status"], "ACTIVE")
        self.assertEqual(self.get_as(self.invitee, "/api/v1/contacts/adult/invitations/").data["count"], 0)

    def test_read_007_no_cross_child_or_family_scope_from_membership_alone(self):
        request_id = self.create_request()
        other_child = User.objects.create_child(alias="m45.read.otherchild")
        FamilyMembership.objects.create(family=self.family, user=other_child)
        self.assertEqual(self.get_as(self.primary,
            f"/api/v1/contacts/adult/children/{other_child.pk}/requests/").status_code, 404)
        # El adulto de la misma familia pero sin tutela sobre este menor no puede leer.
        FamilyMembership.objects.create(family=self.family, user=self.outsider)
        self.assertEqual(self.get_as(self.outsider, self.requests_url).status_code, 404)
        self.assertEqual(self.get_as(self.secondary, self.requests_url).data["results"][0]["id"], request_id)

    def test_read_008_pagination_and_invalid_page_require_current_scope(self):
        self.create_request()
        self.assertEqual(self.get_as(self.primary, self.requests_url + "?page=1").status_code, 200)
        self.assertEqual(self.get_as(self.primary, self.requests_url + "?page=99").status_code, 404)
        self.assertEqual(self.get_as(self.outsider, self.requests_url + "?page=99").status_code, 404)
        self.assertEqual(AdultContactRequest.objects.count(), 1)


class AdultReadAPIDisabledTests(TransactionTestCase):
    def test_read_009_feature_flag_off_returns_404_for_all_read_routes(self):
        with override_settings(M45_ADULT_ADMIN_API_ENABLED=False):
            client = APIClient()
            for url in (
                f"/api/v1/contacts/adult/children/{uuid.uuid4()}/requests/",
                f"/api/v1/contacts/adult/children/{uuid.uuid4()}/relationships/",
                "/api/v1/contacts/adult/invitations/",
                f"/api/v1/contacts/adult/requests/{uuid.uuid4()}/",
            ):
                self.assertEqual(client.get(url).status_code, 404)
