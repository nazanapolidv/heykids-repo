from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

from django.db import close_old_connections
from django.test import TransactionTestCase

from modules.accounts.models import User
from modules.contacts.models import (
    ContactDiscoveryToken,
    ContactPair,
    DiscoveryTokenStatus,
)
from modules.contacts.services import (
    generate_discovery_token,
    get_or_create_contact_pair,
)


class ContactBaseServiceConcurrencyTests(TransactionTestCase):
    """
    Pruebas concurrentes de las primitivas base de Contacts.

    Cada worker utiliza su propia conexión a PostgreSQL para validar
    realmente el comportamiento de select_for_update().
    """

    def setUp(self):
        self.child_a = User.objects.create_child(
            alias="concurrency.base.a",
        )
        self.child_b = User.objects.create_child(
            alias="concurrency.base.b",
        )

    def _create_pair_worker(
        self,
        *,
        reverse: bool,
        barrier: Barrier,
    ):
        close_old_connections()

        try:
            first = User.objects.get(
                pk=(
                    self.child_b.pk
                    if reverse
                    else self.child_a.pk
                )
            )
            second = User.objects.get(
                pk=(
                    self.child_a.pk
                    if reverse
                    else self.child_b.pk
                )
            )

            barrier.wait(timeout=5)

            pair = get_or_create_contact_pair(
                child_one=first,
                child_two=second,
            )

            return pair.pk
        finally:
            close_old_connections()

    def _generate_token_worker(
        self,
        *,
        barrier: Barrier,
    ):
        close_old_connections()

        try:
            child = User.objects.get(
                pk=self.child_a.pk,
            )

            barrier.wait(timeout=5)

            token, raw_token = generate_discovery_token(
                child=child,
            )

            return token.pk, raw_token
        finally:
            close_old_connections()

    def test_base_concurrency_001_reverse_pair_creation_produces_one_pair(self):
        barrier = Barrier(2)

        with ThreadPoolExecutor(
            max_workers=2
        ) as executor:
            future_ab = executor.submit(
                self._create_pair_worker,
                reverse=False,
                barrier=barrier,
            )
            future_ba = executor.submit(
                self._create_pair_worker,
                reverse=True,
                barrier=barrier,
            )

            pair_ab_id = future_ab.result(
                timeout=10
            )
            pair_ba_id = future_ba.result(
                timeout=10
            )

        self.assertEqual(
            pair_ab_id,
            pair_ba_id,
        )

        self.assertEqual(
            ContactPair.objects.count(),
            1,
        )

        pair = ContactPair.objects.get()

        expected_a, expected_b = sorted(
            (self.child_a, self.child_b),
            key=lambda user: user.id,
        )

        self.assertEqual(
            pair.child_a_id,
            expected_a.pk,
        )
        self.assertEqual(
            pair.child_b_id,
            expected_b.pk,
        )

    def test_base_concurrency_002_simultaneous_token_generation_keeps_one_issued(
        self,
    ):
        barrier = Barrier(2)

        with ThreadPoolExecutor(
            max_workers=2
        ) as executor:
            future_one = executor.submit(
                self._generate_token_worker,
                barrier=barrier,
            )
            future_two = executor.submit(
                self._generate_token_worker,
                barrier=barrier,
            )

            token_one_id, raw_one = (
                future_one.result(timeout=10)
            )
            token_two_id, raw_two = (
                future_two.result(timeout=10)
            )

        self.assertNotEqual(
            token_one_id,
            token_two_id,
        )
        self.assertNotEqual(
            raw_one,
            raw_two,
        )

        self.assertEqual(
            ContactDiscoveryToken.objects.filter(
                child=self.child_a,
            ).count(),
            2,
        )

        self.assertEqual(
            ContactDiscoveryToken.objects.filter(
                child=self.child_a,
                status=DiscoveryTokenStatus.ISSUED,
            ).count(),
            1,
        )

        self.assertEqual(
            ContactDiscoveryToken.objects.filter(
                child=self.child_a,
                status=DiscoveryTokenStatus.REVOKED,
            ).count(),
            1,
        )
