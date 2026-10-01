from concurrent.futures import ThreadPoolExecutor
from threading import Event
from uuid import UUID

from django.db import (
    close_old_connections,
    connection,
    connections,
)
from django.test import (
    SimpleTestCase,
    TransactionTestCase,
)

from modules.common.locking import (
    AUTHORIZATION_LOCK_NAMESPACE,
)
from modules.risk.exceptions import RiskValidationError
from modules.risk.locking import (
    RISK_LOCK_NAMESPACE,
    ordered_subject_child_ids,
    risk_lock_key,
    risk_transaction,
)


class RiskLockingUnitTests(SimpleTestCase):
    def test_risk_namespace_is_distinct_from_authorization(self):
        self.assertNotEqual(
            RISK_LOCK_NAMESPACE,
            AUTHORIZATION_LOCK_NAMESPACE,
        )

    def test_lock_key_is_stable(self):
        subject_id = UUID(
            "12345678-1234-5678-1234-567812345678"
        )

        first = risk_lock_key(subject_id)
        second = risk_lock_key(subject_id)

        self.assertEqual(first, second)
        self.assertGreaterEqual(first, -(2**31))
        self.assertLessEqual(first, (2**31) - 1)

    def test_different_uuid_has_different_test_key(self):
        first = risk_lock_key(UUID(int=1))
        second = risk_lock_key(UUID(int=2))

        self.assertNotEqual(first, second)

    def test_subject_ids_are_unique_and_uuid_sorted(self):
        ids = (
            UUID(int=30),
            UUID(int=10),
            UUID(int=20),
            UUID(int=10),
        )

        self.assertEqual(
            ordered_subject_child_ids(ids),
            (
                UUID(int=10),
                UUID(int=20),
                UUID(int=30),
            ),
        )

    def test_empty_subject_ids_are_rejected(self):
        with self.assertRaises(RiskValidationError):
            ordered_subject_child_ids(())

    def test_non_uuid_subject_is_rejected(self):
        with self.assertRaises(RiskValidationError):
            ordered_subject_child_ids(
                (UUID(int=1), "not-a-uuid")
            )


class RiskLockingPostgresTests(TransactionTestCase):
    reset_sequences = False

    def _try_lock(
        self,
        *,
        subject_id,
        started,
    ):
        close_old_connections()

        try:
            started.set()

            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    SELECT pg_try_advisory_xact_lock(
                        %s,
                        %s
                    )
                    """,
                    [
                        RISK_LOCK_NAMESPACE,
                        risk_lock_key(subject_id),
                    ],
                )

                return cursor.fetchone()[0]

        finally:
            connections.close_all()

    def test_lock_is_held_until_risk_transaction_finishes(self):
        self.assertEqual(
            connection.vendor,
            "postgresql",
        )

        subject_id = UUID(int=100)
        started = Event()

        with risk_transaction((subject_id,)):
            with ThreadPoolExecutor(
                max_workers=1
            ) as executor:
                future = executor.submit(
                    self._try_lock,
                    subject_id=subject_id,
                    started=started,
                )

                self.assertTrue(
                    started.wait(timeout=10)
                )

                self.assertFalse(
                    future.result(timeout=10)
                )

        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT pg_try_advisory_xact_lock(
                    %s,
                    %s
                )
                """,
                [
                    RISK_LOCK_NAMESPACE,
                    risk_lock_key(subject_id),
                ],
            )

            self.assertTrue(cursor.fetchone()[0])

    def test_different_subject_can_lock_concurrently(self):
        first_subject = UUID(int=200)
        second_subject = UUID(int=201)
        started = Event()

        with risk_transaction((first_subject,)):
            with ThreadPoolExecutor(
                max_workers=1
            ) as executor:
                future = executor.submit(
                    self._try_lock,
                    subject_id=second_subject,
                    started=started,
                )

                self.assertTrue(
                    started.wait(timeout=10)
                )

                self.assertTrue(
                    future.result(timeout=10)
                )
