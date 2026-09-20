"""
Pruebas de concurrencia de la creacion de ADD.

No implementan aprobaciones parentales ni conceden
autorizaciones efectivas de comunicacion.
"""

import uuid
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

from django.db import connections
from django.test import TransactionTestCase

from modules.accounts.models import User

from modules.families.models import (
    Family,
    FamilyMembership,
    GuardianRelationship,
    GuardianRole,
)

from modules.contacts.adult_models import (
    AdultContactRequest,
    AdultContactOperation,
)

from modules.contacts.adult_add_services import (
    AdultAddAlreadyPendingError,
    create_adult_contact_request,
)

from modules.audit.models import AuditEvent


class AdultAddConcurrencyTests(TransactionTestCase):
    """
    Cada worker utiliza su propia conexion PostgreSQL.

    La compuerta de autorizacion compartida debe
    serializar las intervenciones concurrentes.
    """

    def setUp(self):
        self.guardian = User.objects.create_adult(
            email="add.conc.guardian@example.com",
            alias="add.conc.guardian",
            password="TestPassword123!",
        )

        self.child = User.objects.create_child(
            alias="add.conc.child",
        )

        self.adult = User.objects.create_adult(
            email="add.conc.adult@example.com",
            alias="add.conc.adult",
            password="TestPassword123!",
        )

        self.family = Family.objects.create(
            name="ADD Concurrency Family",
            created_by=self.guardian,
        )

        FamilyMembership.objects.create(
            family=self.family,
            user=self.guardian,
        )

        FamilyMembership.objects.create(
            family=self.family,
            user=self.child,
        )

        GuardianRelationship.objects.create(
            family=self.family,
            guardian=self.guardian,
            child=self.child,
            role=GuardianRole.PRIMARY,
            created_by=self.guardian,
        )


        # Ambos intentos concurrentes deben cumplir
        # el requisito de doble tutela vigente.

        self.secondary = User.objects.create_adult(
            email="add.conc.secondary@example.com",
            alias="add.conc.secondary",
            password="TestPassword123!",
        )

        FamilyMembership.objects.create(
            family=self.family,
            user=self.secondary,
        )

        GuardianRelationship.objects.create(
            family=self.family,
            guardian=self.secondary,
            child=self.child,
            role=GuardianRole.SECONDARY,
            created_by=self.guardian,
        )

        self.operation_id = uuid.uuid4()

    def _worker(self, operation_id, barrier):
        """
        Inicia la operacion desde una conexion propia.

        La barrera sincroniza el comienzo de ambos
        intentos, pero no determina cual adquiere
        primero el advisory lock.
        """

        connections.close_all()

        try:
            barrier.wait(timeout=10)

            return create_adult_contact_request(
                operation_id=operation_id,
                actor_id=self.guardian.pk,
                child_id=self.child.pk,
                adult_id=self.adult.pk,
                family_id=self.family.pk,
            )

        finally:
            connections.close_all()

    def _assert_single_add(self):
        """
        Comprueba los efectos persistidos.

        Debe existir una unica solicitud pendiente,
        una unica operacion durable y un evento Audit.
        """

        self.assertEqual(
            AdultContactRequest.objects.count(),
            1,
        )

        request = AdultContactRequest.objects.get()

        self.assertEqual(request.operation, "ADD")
        self.assertEqual(request.status, "PENDING")
        self.assertEqual(
            request.adult_decision,
            "PENDING",
        )

        self.assertEqual(
            AdultContactOperation.objects.count(),
            1,
        )

        operation = AdultContactOperation.objects.get()

        self.assertEqual(
            operation.result_reference,
            request.pk,
        )

        self.assertEqual(
            operation.status,
            "COMPLETED",
        )

        self.assertEqual(
            AuditEvent.objects.filter(
                event_type="adult_contact.add_requested",
                resource_id=request.pk,
            ).count(),
            1,
        )

        return request

    def test_add_conc_001_same_uuid_is_idempotent(self):
        """
        ADD-CONC-001:

        Dos intervenciones simultaneas con el mismo
        UUID generan una sola solicitud administrativa.

        Una intervencion crea la solicitud y la otra
        recupera el resultado previamente confirmado.
        """

        barrier = Barrier(2)

        with ThreadPoolExecutor(
            max_workers=2,
        ) as executor:

            first_future = executor.submit(
                self._worker,
                self.operation_id,
                barrier,
            )

            second_future = executor.submit(
                self._worker,
                self.operation_id,
                barrier,
            )

            first_result = first_future.result(
                timeout=30,
            )

            second_result = second_future.result(
                timeout=30,
            )

        request = self._assert_single_add()

        self.assertEqual(
            first_result[0],
            request.pk,
        )

        self.assertEqual(
            second_result[0],
            request.pk,
        )

        self.assertEqual(
            sorted([
                first_result[1],
                second_result[1],
            ]),
            [False, True],
        )

        self.assertEqual(
            AdultContactOperation.objects.get().pk,
            self.operation_id,
        )

    def test_add_conc_002_different_uuids_reject_duplicate(self):
        """
        ADD-CONC-002:

        Dos operaciones diferentes intentan crear
        simultaneamente un ADD para la misma pareja.

        Una confirma la solicitud y la otra encuentra
        una solicitud pendiente ya existente.
        """

        barrier = Barrier(2)

        first_operation_id = uuid.uuid4()
        second_operation_id = uuid.uuid4()

        with ThreadPoolExecutor(
            max_workers=2,
        ) as executor:

            first_future = executor.submit(
                self._worker,
                first_operation_id,
                barrier,
            )

            second_future = executor.submit(
                self._worker,
                second_operation_id,
                barrier,
            )

            results = []
            rejected = 0

            for future in (
                first_future,
                second_future,
            ):
                try:
                    results.append(
                        future.result(timeout=30)
                    )

                except AdultAddAlreadyPendingError:
                    rejected += 1

        self.assertEqual(
            len(results),
            1,
        )

        self.assertEqual(
            rejected,
            1,
        )

        request = self._assert_single_add()

        self.assertEqual(
            results[0],
            (request.pk, False),
        )

        self.assertIn(
            AdultContactOperation.objects.get().pk,
            {
                first_operation_id,
                second_operation_id,
            },
        )
