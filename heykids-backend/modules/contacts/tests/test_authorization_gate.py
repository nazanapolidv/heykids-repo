from concurrent.futures import ThreadPoolExecutor
from threading import Event

from django.db import close_old_connections
from django.test import TransactionTestCase

from modules.accounts.models import User
from modules.common.locking import authorization_transaction
from modules.contacts.models import (
    ContactApproval,
    ContactApprovalDecision,
    ContactBlockStatus,
    ContactRelationship,
    ContactRelationshipStatus,
)
from modules.contacts.services import (
    block_contact,
    create_contact_request_by_alias,
    decide_contact_request,
    resolve_contact_block,
    revoke_contact_relationship,
)
from modules.families.models import (
    Family,
    FamilyMembership,
    GuardianRelationship,
    GuardianRole,
)


class ContactAuthorizationGateIntegrationTests(
    TransactionTestCase
):
    """
    Verifica la integración real entre las mutaciones de Contacts
    y la compuerta global de autorización que consumirá Messaging.

    El holder adquiere el advisory lock desde una conexión
    PostgreSQL y la mutación se ejecuta desde otra conexión.

    Mientras el holder conserva la compuerta, la mutación no debe
    completar. Al liberar el gate, debe continuar normalmente.
    """

    def setUp(self):
        self.primary_a = User.objects.create_adult(
            email="auth-gate-primary-a@example.com",
            alias="auth.gate.primary.a",
            password="SecurePassword123!",
        )
        self.primary_b = User.objects.create_adult(
            email="auth-gate-primary-b@example.com",
            alias="auth.gate.primary.b",
            password="SecurePassword123!",
        )

        self.child_a = User.objects.create_child(
            alias="auth.gate.child.a",
        )
        self.child_b = User.objects.create_child(
            alias="auth.gate.child.b",
        )

        self.family_a = Family.objects.create(
            name="Authorization Gate Family A",
            created_by=self.primary_a,
        )
        self.family_b = Family.objects.create(
            name="Authorization Gate Family B",
            created_by=self.primary_b,
        )

        for family, guardian, child in (
            (
                self.family_a,
                self.primary_a,
                self.child_a,
            ),
            (
                self.family_b,
                self.primary_b,
                self.child_b,
            ),
        ):
            FamilyMembership.objects.create(
                family=family,
                user=guardian,
            )
            FamilyMembership.objects.create(
                family=family,
                user=child,
            )

            GuardianRelationship.objects.create(
                family=family,
                guardian=guardian,
                child=child,
                role=GuardianRole.PRIMARY,
                created_by=guardian,
            )

        self.contact_request = (
            create_contact_request_by_alias(
                requester=self.child_a,
                alias=self.child_b.alias,
            )
        )

        self.approval_a = ContactApproval.objects.get(
            contact_request=self.contact_request,
            child=self.child_a,
        )
        self.approval_b = ContactApproval.objects.get(
            contact_request=self.contact_request,
            child=self.child_b,
        )

    def _activate_relationship(self):
        decide_contact_request(
            guardian=self.primary_a,
            approval_id=self.approval_a.pk,
            decision=ContactApprovalDecision.APPROVED,
        )
        decide_contact_request(
            guardian=self.primary_b,
            approval_id=self.approval_b.pk,
            decision=ContactApprovalDecision.APPROVED,
        )

        return ContactRelationship.objects.get(
            source_request=self.contact_request,
        )

    def _assert_waits_for_authorization_gate(
        self,
        *,
        mutation,
    ):
        holder_acquired = Event()
        release_holder = Event()
        mutation_started = Event()
        mutation_finished = Event()

        def holder():
            close_old_connections()

            try:
                with authorization_transaction():
                    holder_acquired.set()

                    if not release_holder.wait(timeout=10):
                        raise AssertionError(
                            "No se liberó el authorization gate "
                            "a tiempo."
                        )
            finally:
                close_old_connections()

        def mutate():
            close_old_connections()

            try:
                mutation_started.set()

                result = mutation()

                mutation_finished.set()

                return result
            finally:
                close_old_connections()

        with ThreadPoolExecutor(max_workers=2) as executor:
            future_holder = executor.submit(holder)

            self.assertTrue(
                holder_acquired.wait(timeout=10)
            )

            future_mutation = executor.submit(mutate)

            self.assertTrue(
                mutation_started.wait(timeout=10)
            )

            try:
                # El holder no posee locks de negocio.
                # Si la mutación queda esperando en este punto,
                # está contendiendo por authorization_transaction.
                self.assertFalse(
                    mutation_finished.wait(timeout=0.2)
                )
            finally:
                release_holder.set()

            future_holder.result(timeout=20)
            result = future_mutation.result(timeout=20)

        self.assertTrue(mutation_finished.is_set())

        return result

    def test_auth_gate_001_final_approval_waits_for_gate(
        self,
    ):
        decide_contact_request(
            guardian=self.primary_a,
            approval_id=self.approval_a.pk,
            decision=ContactApprovalDecision.APPROVED,
        )

        result = self._assert_waits_for_authorization_gate(
            mutation=lambda: decide_contact_request(
                guardian=User.objects.get(
                    pk=self.primary_b.pk,
                ),
                approval_id=self.approval_b.pk,
                decision=ContactApprovalDecision.APPROVED,
            )
        )

        self.assertEqual(
            result.pk,
            self.contact_request.pk,
        )
        self.assertTrue(
            ContactRelationship.objects.filter(
                source_request=self.contact_request,
                status=ContactRelationshipStatus.ACTIVE,
            ).exists()
        )

    def test_auth_gate_002_revocation_waits_for_gate(
        self,
    ):
        relationship = self._activate_relationship()

        result = self._assert_waits_for_authorization_gate(
            mutation=lambda: revoke_contact_relationship(
                guardian=User.objects.get(
                    pk=self.primary_a.pk,
                ),
                relationship_id=relationship.pk,
            )
        )

        self.assertEqual(result.pk, relationship.pk)

        relationship.refresh_from_db()

        self.assertEqual(
            relationship.status,
            ContactRelationshipStatus.REVOKED,
        )

    def test_auth_gate_003_block_waits_for_gate(
        self,
    ):
        relationship = self._activate_relationship()

        block = self._assert_waits_for_authorization_gate(
            mutation=lambda: block_contact(
                blocker=User.objects.get(
                    pk=self.child_a.pk,
                ),
                relationship_id=relationship.pk,
            )
        )

        self.assertEqual(
            block.status,
            ContactBlockStatus.ACTIVE,
        )

    def test_auth_gate_004_resolution_waits_for_gate(
        self,
    ):
        relationship = self._activate_relationship()

        block = block_contact(
            blocker=self.child_a,
            relationship_id=relationship.pk,
        )

        result = self._assert_waits_for_authorization_gate(
            mutation=lambda: resolve_contact_block(
                guardian=User.objects.get(
                    pk=self.primary_a.pk,
                ),
                block_id=block.pk,
            )
        )

        self.assertEqual(result.pk, block.pk)

        block.refresh_from_db()

        self.assertEqual(
            block.status,
            ContactBlockStatus.RESOLVED,
        )
