from django.test import TestCase

from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.test import APIRequestFactory, force_authenticate
from rest_framework.views import APIView

from modules.accounts.models import User
from modules.accounts.permissions import IsChild
from modules.contacts.api.exceptions import translate_contact_error
from modules.contacts.exceptions import (
    ContactBlockConflictError,
    ContactBlockResolutionNotFoundError,
    ContactDecisionInvalidError,
    ContactDomainError,
    DiscoveryTokenGenerationError,
    DiscoveryTokenInvalidError,
)
from modules.contacts.permissions import IsActiveAccount


class ChildProbeView(APIView):
    permission_classes = (
        IsAuthenticated,
        IsActiveAccount,
        IsChild,
    )

    def get(self, request):
        return Response({"ok": True})


class ErrorProbeView(APIView):
    permission_classes = ()
    error_class = ContactBlockConflictError

    def get(self, request):
        raise translate_contact_error(self.error_class())


class ContactAPIFoundationTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.child = User.objects.create_child(
            alias="api.foundation.child",
        )
        cls.adult = User.objects.create_adult(
            email="api-foundation@example.com",
            alias="api.foundation.adult",
            password="SecurePassword123!",
        )

    def setUp(self):
        self.factory = APIRequestFactory()

    def _child_response(self, user=None):
        request = self.factory.get("/api/v1/contacts/probe/")

        if user is not None:
            force_authenticate(request, user=user)

        return ChildProbeView.as_view()(request)

    def test_api_foundation_001_anonymous_denied(self):
        response = self._child_response()

        self.assertEqual(
            response.status_code,
            status.HTTP_401_UNAUTHORIZED,
        )

    def test_api_foundation_002_active_child_allowed(self):
        response = self._child_response(self.child)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data, {"ok": True})

    def test_api_foundation_003_adult_denied_child_operation(self):
        response = self._child_response(self.adult)

        self.assertEqual(
            response.status_code,
            status.HTTP_403_FORBIDDEN,
        )

    def test_api_foundation_004_inactive_child_denied(self):
        # La instancia permanece desactualizada deliberadamente.
        User.objects.filter(pk=self.child.pk).update(
            is_active=False,
        )

        response = self._child_response(self.child)

        self.assertEqual(
            response.status_code,
            status.HTTP_403_FORBIDDEN,
        )

    def test_api_foundation_005_domain_errors_map_to_http(self):
        cases = (
            (ContactBlockResolutionNotFoundError, 404),
            (ContactDecisionInvalidError, 400),
            (ContactBlockConflictError, 409),
            (DiscoveryTokenGenerationError, 503),
        )

        for error_class, expected_status in cases:
            with self.subTest(error=error_class.__name__):
                translated = translate_contact_error(
                    error_class()
                )
                self.assertEqual(
                    translated.status_code,
                    expected_status,
                )

    def test_api_foundation_006_discovery_error_is_neutral(self):
        translated = translate_contact_error(
            DiscoveryTokenInvalidError()
        )

        self.assertEqual(translated.status_code, 400)
        self.assertNotIn(
            "token",
            str(translated.detail).lower(),
        )

    def test_api_foundation_007_unknown_domain_error_fails_closed(self):
        translated = translate_contact_error(
            ContactDomainError()
        )

        self.assertEqual(translated.status_code, 500)

    def test_api_foundation_008_non_domain_error_is_not_swallowed(self):
        with self.assertRaises(TypeError):
            translate_contact_error(ValueError("programming error"))

    def test_api_foundation_009_conflict_response_is_structured(self):
        request = self.factory.get("/api/v1/contacts/probe/")

        response = ErrorProbeView.as_view()(request)

        self.assertEqual(response.status_code, 409)
        self.assertEqual(
            response.data["detail"],
            "La operación no es compatible con el estado actual.",
        )
