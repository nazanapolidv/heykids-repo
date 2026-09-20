"""Tests de la frontera compartida: utilizar PostgreSQL real."""
from datetime import date
from threading import Thread
from unittest.mock import patch

from django.db import close_old_connections, connection, transaction
from django.test import TestCase, TransactionTestCase

from modules.accounts.services import register_adult
from modules.common.locking import (
    AUTHORIZATION_LOCK_NAMESPACE,
    AUTHORIZATION_LOCK_KEY,
    authorization_transaction,
)
from modules.families.authorization import family_authorization_transaction
from modules.families.models import Family
from modules.families.services import create_family, create_child_in_family


class FamilyGateTransactionalTests(TransactionTestCase):
    def setUp(self):
        self.guardian = register_adult(
            email="family.gate.guardian@example.com",
            alias="family.gate.guardian",
            password="StrongPass-8472!x",
        )

    def test_gate_001_family_create_enters_shared_gate(self):
        with patch(
            "modules.families.authorization.authorization_transaction",
            wraps=authorization_transaction,
        ) as gate:
            family = create_family(creator=self.guardian, name="Gate family")
        self.assertEqual(gate.call_count, 1)
        self.assertTrue(Family.objects.filter(pk=family.pk).exists())

    def test_gate_002_incompatible_outer_transaction_is_rejected(self):
        with transaction.atomic():
            with self.assertRaisesRegex(RuntimeError, "compuerta"):
                create_family(creator=self.guardian, name="Denied nested family")
        self.assertFalse(Family.objects.filter(name="Denied nested family").exists())

    def test_gate_003_other_connection_cannot_enter_while_held(self):
        attempts = []

        def worker():
            close_old_connections()
            try:
                from django.db import connection as worker_connection
                with worker_connection.cursor() as cursor:
                    cursor.execute(
                        "SELECT pg_try_advisory_xact_lock(%s, %s)",
                        [AUTHORIZATION_LOCK_NAMESPACE, AUTHORIZATION_LOCK_KEY],
                    )
                    attempts.append(cursor.fetchone()[0])
            finally:
                close_old_connections()

        with family_authorization_transaction():
            thread = Thread(target=worker)
            thread.start()
            thread.join(timeout=10)
            self.assertFalse(thread.is_alive(), "Worker sin respuesta")
        self.assertEqual(attempts, [False])


class FamilyGateDjangoTestCaseTests(TestCase):
    def setUp(self):
        self.guardian = register_adult(
            email="family.gate.testcase@example.com",
            alias="family.gate.testcase",
            password="StrongPass-8472!x",
        )

    def test_gate_004_existing_testcase_writes_still_use_gate(self):
        family = create_family(creator=self.guardian, name="TestCase gate")
        child = create_child_in_family(
            family=family,
            actor=self.guardian,
            alias="family.gate.testcase.child",
            birth_date=date(2015, 6, 15),
            pin="482731",
        )
        self.assertEqual(child.guardian_relationships_as_child.filter(
            family=family, status="ACTIVE",
        ).count(), 1)
