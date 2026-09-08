from concurrent.futures import ThreadPoolExecutor
from threading import Event

from django.db import close_old_connections, transaction
from django.test import TestCase, TransactionTestCase

from modules.common.locking import authorization_transaction


class AuthorizationTransactionTests(TransactionTestCase):
    def test_locking_001_rejects_existing_transaction(self):
        with transaction.atomic():
            with self.assertRaises(RuntimeError):
                with authorization_transaction():
                    self.fail("No debe ingresar a la compuerta")

    def test_locking_002_serializes_two_connections(self):
        holder_acquired = Event()
        release_holder = Event()
        waiter_started = Event()
        waiter_acquired = Event()

        def holder():
            close_old_connections()
            try:
                with authorization_transaction():
                    holder_acquired.set()

                    if not release_holder.wait(timeout=10):
                        raise AssertionError(
                            "No se liberó el holder a tiempo."
                        )
            finally:
                close_old_connections()

        def waiter():
            close_old_connections()
            try:
                waiter_started.set()

                with authorization_transaction():
                    waiter_acquired.set()
            finally:
                close_old_connections()

        with ThreadPoolExecutor(max_workers=2) as executor:
            future_holder = executor.submit(holder)

            try:
                self.assertTrue(
                    holder_acquired.wait(timeout=10)
                )

                future_waiter = executor.submit(waiter)

                self.assertTrue(
                    waiter_started.wait(timeout=10)
                )

                # Mientras la primera transacción conserva
                # la compuerta, la segunda no debe adquirirla.
                self.assertFalse(
                    waiter_acquired.wait(timeout=0.2)
                )
            finally:
                release_holder.set()

            future_holder.result(timeout=20)
            future_waiter.result(timeout=20)

        self.assertTrue(waiter_acquired.is_set())

    def test_locking_003_rollback_releases_lock(self):
        with self.assertRaises(ValueError):
            with authorization_transaction():
                raise ValueError("Rollback de prueba")

        def acquire_after_rollback():
            close_old_connections()
            try:
                with authorization_transaction():
                    return True
            finally:
                close_old_connections()

        with ThreadPoolExecutor(max_workers=1) as executor:
            future = executor.submit(acquire_after_rollback)
            self.assertTrue(future.result(timeout=20))

class AuthorizationTransactionTestCaseCompatibilityTests(TestCase):
    def test_locking_004_allows_django_testcase_wrapper(self):
        with authorization_transaction():
            self.assertTrue(transaction.get_connection().in_atomic_block)