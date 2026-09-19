import uuid

from django.db import IntegrityError, transaction
from django.test import TransactionTestCase
from django.utils import timezone

from modules.accounts.models import User

from modules.contacts.models import (
    AdultContactRequest,
    AdultContactRelationship,
    AdultContactSuspension,
    AdultCommunicationRestriction,
    AdultContactOperation,
)


class AdultContactIntegrityTests(TransactionTestCase):
    """
    Pruebas fisicas de integridad de Contacts M4.5.

    No representan procedimientos administrativos
    completos ni conceden autorizaciones funcionales.

    Los servicios de autorizacion se implementaran
    en un bloque posterior.
    """

    def setUp(self):
        self.child = User.objects.create_child(
            alias="adc.integrity.child",
        )

        self.adult = User.objects.create_adult(
            email="adc.integrity.adult@example.com",
            alias="adc.integrity.adult",
            password="TestPassword123!",
        )

        self.guardian = User.objects.create_adult(
            email="adc.integrity.guardian@example.com",
            alias="adc.integrity.guardian",
            password="TestPassword123!",
        )

    def create_add_request(self, *, approved=False):
        values = {
            "child": self.child,
            "adult": self.adult,
            "requested_by": self.guardian,
            "operation": "ADD",
            "adult_decision": "PENDING",
        }

        if approved:
            values.update({
                "status": "APPROVED",
                "adult_decision": "ACCEPTED",
                "adult_decided_at": timezone.now(),
                "resolved_at": timezone.now(),
            })

        return AdultContactRequest.objects.create(
            **values
        )

    def create_relationship(
        self,
        *,
        source_request=None,
        status="ACTIVE",
    ):
        if source_request is None:
            source_request = self.create_add_request(
                approved=True,
            )

        values = {
            "child": self.child,
            "adult": self.adult,
            "source_request": source_request,
            "status": status,
        }

        if status == "REVOKED":
            values["revoked_at"] = timezone.now()

        return AdultContactRelationship.objects.create(
            **values
        )

    def create_operation(self, *, operation_id=None):
        return AdultContactOperation.objects.create(
            id=operation_id or uuid.uuid4(),
            actor=self.guardian,
            child=self.child,
            adult=self.adult,
            operation_type="SUSPEND",
            request_fingerprint="a" * 64,
            status="COMPLETED",
            completed_at=timezone.now(),
        )

    def test_adc_db_001_pending_add_is_unique(self):
        """
        ADC-DB-001:
        No puede haber dos solicitudes ADD pendientes
        para la misma pareja menor-adulto.
        """

        self.create_add_request()

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                self.create_add_request()

        self.assertEqual(
            AdultContactRequest.objects.count(),
            1,
        )

    def test_adc_db_002_pending_relationship_request_is_unique(self):
        """
        ADC-DB-002:
        No pueden coexistir dos solicitudes
        administrativas pendientes sobre la
        misma relacion de contacto.
        """

        relationship = self.create_relationship()

        AdultContactRequest.objects.create(
            child=self.child,
            adult=self.adult,
            requested_by=self.guardian,
            relationship=relationship,
            operation="REVOKE",
        )

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                AdultContactRequest.objects.create(
                    child=self.child,
                    adult=self.adult,
                    requested_by=self.guardian,
                    relationship=relationship,
                    operation="REACTIVATE",
                )

    def test_adc_db_003_live_relationship_is_unique(self):
        """
        ADC-DB-003:
        Solo puede existir una autorizacion ACTIVE
        o SUSPENDED por pareja menor-adulto.
        """

        self.create_relationship()

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                self.create_relationship(
                    status="SUSPENDED",
                )

        self.assertEqual(
            AdultContactRelationship.objects.count(),
            1,
        )

    def test_adc_db_004_source_request_is_unique(self):
        """
        ADC-DB-004:
        Una solicitud ADD no puede originar
        dos relaciones historicas diferentes.
        """

        source = self.create_add_request(
            approved=True,
        )

        self.create_relationship(
            source_request=source,
            status="REVOKED",
        )

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                self.create_relationship(
                    source_request=source,
                    status="ACTIVE",
                )

    def test_adc_db_005_revoked_relationship_preserves_history(self):
        """
        ADC-DB-005:
        Una autorizacion revocada se conserva
        historicamente y permite crear una nueva
        autorizacion mediante otra solicitud ADD.
        """

        previous = self.create_relationship(
            status="REVOKED",
        )

        current = self.create_relationship(
            status="ACTIVE",
        )

        self.assertNotEqual(
            previous.pk,
            current.pk,
        )

        self.assertNotEqual(
            previous.source_request_id,
            current.source_request_id,
        )

        self.assertTrue(
            AdultContactRelationship.objects.filter(
                pk=previous.pk,
                status="REVOKED",
            ).exists(),
        )

        self.assertTrue(
            AdultContactRelationship.objects.filter(
                pk=current.pk,
                status="ACTIVE",
            ).exists(),
        )

    def test_adc_db_006_open_suspension_is_unique(self):
        """
        ADC-DB-006:
        Una relacion puede conservar un unico
        episodio de suspension abierto.
        """

        relationship = self.create_relationship(
            status="SUSPENDED",
        )

        AdultContactSuspension.objects.create(
            relationship=relationship,
            suspended_by=self.guardian,
            reason="INDIVIDUAL",
        )

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                AdultContactSuspension.objects.create(
                    relationship=relationship,
                    suspended_by=self.guardian,
                    reason="REVOKE_REQUEST",
                )

    def test_adc_db_007_open_restriction_is_unique(self):
        """
        ADC-DB-007:
        Solo puede existir una restriccion
        persistente abierta por pareja menor-adulto.
        """

        relationship = self.create_relationship(
            status="REVOKED",
        )

        AdultCommunicationRestriction.objects.create(
            child=self.child,
            adult=self.adult,
            source_relationship=relationship,
        )

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                AdultCommunicationRestriction.objects.create(
                    child=self.child,
                    adult=self.adult,
                    source_relationship=relationship,
                )

    def test_adc_db_008_operation_uuid_is_unique(self):
        """
        ADC-DB-008:
        Dos operaciones administrativas no pueden
        compartir el mismo UUID.
        """

        operation_id = uuid.uuid4()

        self.create_operation(
            operation_id=operation_id,
        )

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                self.create_operation(
                    operation_id=operation_id,
                )

        self.assertEqual(
            AdultContactOperation.objects.filter(
                pk=operation_id,
            ).count(),
            1,
        )

    def test_adc_db_009_operation_status_time_consistency(self):
        """
        ADC-DB-009:
        Una operacion COMPLETED debe conservar
        su fecha de finalizacion.
        """

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                AdultContactOperation.objects.create(
                    id=uuid.uuid4(),
                    actor=self.guardian,
                    child=self.child,
                    adult=self.adult,
                    operation_type="SUSPEND",
                    request_fingerprint="b" * 64,
                    status="COMPLETED",
                    completed_at=None,
                )

    def test_adc_db_010_revoked_relationship_requires_timestamp(self):
        """
        ADC-DB-010:
        Una relacion REVOKED debe conservar
        la fecha de revocacion.
        """

        source = self.create_add_request(
            approved=True,
        )

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                AdultContactRelationship.objects.create(
                    child=self.child,
                    adult=self.adult,
                    source_request=source,
                    status="REVOKED",
                    revoked_at=None,
                )
