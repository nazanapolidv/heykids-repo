from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

from django.db import close_old_connections
from django.test import TransactionTestCase

from modules.accounts.models import User
from modules.contacts.models import (
    ContactApproval,
    ContactDiscoveryToken,
    ContactPair,
    ContactRequest,
    ContactRequestStatus,
    DiscoveryTokenStatus,
    ContactApprovalDecision,
    ContactRelationship,
    ContactRelationshipStatus,
    ContactBlock,
    ContactBlockReason,
    ContactBlockStatus,
)
from modules.contacts.services import (
    create_contact_request_by_alias,
    create_contact_request_by_token,
    generate_discovery_token,
    get_or_create_contact_pair,
    decide_contact_request,
    cancel_contact_request,
    revoke_contact_relationship,
    block_contact,
    resolve_contact_block,
)
from modules.contacts.exceptions import (
    ContactDecisionConflictError,
    ContactRequestConflictError,
    DiscoveryTokenInvalidError,
    ContactCancellationConflictError,
    ContactDecisionConflictError,
    ContactRevocationConflictError,
    ContactBlockConflictError,
    ContactBlockResolutionConflictError,
)
from modules.families.models import (
    Family,
    FamilyMembership,
    GuardianRelationship,
    GuardianRole,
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


class ContactRequestConcurrencyTests(TransactionTestCase):
    def setUp(self):
        self.primary_a = User.objects.create_adult(
            email="concurrency-request-primary-a@example.com",
            alias="concurrency.request.primary.a",
            password="SecurePassword123!",
        )
        self.primary_b = User.objects.create_adult(
            email="concurrency-request-primary-b@example.com",
            alias="concurrency.request.primary.b",
            password="SecurePassword123!",
        )

        self.child_a = User.objects.create_child(
            alias="concurrency.request.a",
        )
        self.child_b = User.objects.create_child(
            alias="concurrency.request.b",
        )

        self.family_a = Family.objects.create(
            name="Concurrency Request Family A",
            created_by=self.primary_a,
        )
        self.family_b = Family.objects.create(
            name="Concurrency Request Family B",
            created_by=self.primary_b,
        )

        FamilyMembership.objects.create(
            family=self.family_a,
            user=self.primary_a,
        )
        FamilyMembership.objects.create(
            family=self.family_a,
            user=self.child_a,
        )
        FamilyMembership.objects.create(
            family=self.family_b,
            user=self.primary_b,
        )
        FamilyMembership.objects.create(
            family=self.family_b,
            user=self.child_b,
        )

        GuardianRelationship.objects.create(
            family=self.family_a,
            guardian=self.primary_a,
            child=self.child_a,
            role=GuardianRole.PRIMARY,
            created_by=self.primary_a,
        )
        GuardianRelationship.objects.create(
            family=self.family_b,
            guardian=self.primary_b,
            child=self.child_b,
            role=GuardianRole.PRIMARY,
            created_by=self.primary_b,
        )

    def _request_worker(
        self,
        *,
        requester_id,
        target_alias,
        barrier: Barrier,
    ):
        close_old_connections()

        try:
            requester = User.objects.get(
                pk=requester_id,
            )

            barrier.wait(timeout=5)

            try:
                contact_request = (
                    create_contact_request_by_alias(
                        requester=requester,
                        alias=target_alias,
                    )
                )
            except ContactRequestConflictError:
                return "conflict", None

            return "created", contact_request.pk
        finally:
            close_old_connections()

    def test_request_concurrency_001_reverse_requests_create_one_pending_request(
        self,
    ):
        barrier = Barrier(2)

        with ThreadPoolExecutor(
            max_workers=2
        ) as executor:
            future_ab = executor.submit(
                self._request_worker,
                requester_id=self.child_a.pk,
                target_alias=self.child_b.alias,
                barrier=barrier,
            )
            future_ba = executor.submit(
                self._request_worker,
                requester_id=self.child_b.pk,
                target_alias=self.child_a.alias,
                barrier=barrier,
            )

            result_ab = future_ab.result(
                timeout=10
            )
            result_ba = future_ba.result(
                timeout=10
            )

        outcomes = {
            result_ab[0],
            result_ba[0],
        }

        self.assertEqual(
            outcomes,
            {
                "created",
                "conflict",
            },
        )

        self.assertEqual(
            ContactPair.objects.count(),
            1,
        )

        pending_requests = ContactRequest.objects.filter(
            status=ContactRequestStatus.PENDING,
        )

        self.assertEqual(
            pending_requests.count(),
            1,
        )

        contact_request = pending_requests.get()

        self.assertSetEqual(
            {
                contact_request.requester_id,
                contact_request.target_id,
            },
            {
                self.child_a.pk,
                self.child_b.pk,
            },
        )

        approvals = ContactApproval.objects.filter(
            contact_request=contact_request,
        )

        self.assertEqual(
            approvals.count(),
            2,
        )

        self.assertSetEqual(
            set(
                approvals.values_list(
                    "child_id",
                    flat=True,
                )
            ),
            {
                self.child_a.pk,
                self.child_b.pk,
            },
        )

    def test_request_concurrency_002_same_direction_creates_one_pending_request(
        self,
    ):
        barrier = Barrier(2)

        with ThreadPoolExecutor(
            max_workers=2
        ) as executor:
            future_1 = executor.submit(
                self._request_worker,
                requester_id=self.child_a.pk,
                target_alias=self.child_b.alias,
                barrier=barrier,
            )
            future_2 = executor.submit(
                self._request_worker,
                requester_id=self.child_a.pk,
                target_alias=self.child_b.alias,
                barrier=barrier,
            )

            result_1 = future_1.result(timeout=10)
            result_2 = future_2.result(timeout=10)

        outcomes = [
            result_1[0],
            result_2[0],
        ]

        self.assertEqual(
            outcomes.count("created"),
            1,
        )
        self.assertEqual(
            outcomes.count("conflict"),
            1,
        )

        self.assertEqual(
            ContactPair.objects.count(),
            1,
        )

        pending_requests = ContactRequest.objects.filter(
            status=ContactRequestStatus.PENDING,
        )

        self.assertEqual(
            pending_requests.count(),
            1,
        )

        contact_request = pending_requests.get()

        self.assertEqual(
            contact_request.requester_id,
            self.child_a.pk,
        )
        self.assertEqual(
            contact_request.target_id,
            self.child_b.pk,
        )

        approvals = ContactApproval.objects.filter(
            contact_request=contact_request,
        )

        self.assertEqual(
            approvals.count(),
            2,
        )

        self.assertSetEqual(
            set(
                approvals.values_list(
                    "child_id",
                    flat=True,
                )
            ),
            {
                self.child_a.pk,
                self.child_b.pk,
            },
        )

class DiscoveryTokenConsumptionConcurrencyTests(
    TransactionTestCase
):
    def setUp(self):
        self.primary_requesters = (
            User.objects.create_adult(
                email=(
                    "concurrency-token-requesters"
                    "@example.com"
                ),
                alias="conc.token.req.primary",
                password="SecurePassword123!",
            )
        )

        self.primary_target = User.objects.create_adult(
            email="concurrency-token-target@example.com",
            alias="conc.token.tgt.primary",
            password="SecurePassword123!",
        )

        self.requester_a = User.objects.create_child(
            alias="concurrency.token.requester.a",
        )
        self.requester_c = User.objects.create_child(
            alias="concurrency.token.requester.c",
        )
        self.target = User.objects.create_child(
            alias="concurrency.token.target",
        )

        self.family_requesters = Family.objects.create(
            name="Concurrency Token Requesters",
            created_by=self.primary_requesters,
        )
        self.family_target = Family.objects.create(
            name="Concurrency Token Target",
            created_by=self.primary_target,
        )

        FamilyMembership.objects.create(
            family=self.family_requesters,
            user=self.primary_requesters,
        )
        FamilyMembership.objects.create(
            family=self.family_requesters,
            user=self.requester_a,
        )
        FamilyMembership.objects.create(
            family=self.family_requesters,
            user=self.requester_c,
        )

        FamilyMembership.objects.create(
            family=self.family_target,
            user=self.primary_target,
        )
        FamilyMembership.objects.create(
            family=self.family_target,
            user=self.target,
        )

        GuardianRelationship.objects.create(
            family=self.family_requesters,
            guardian=self.primary_requesters,
            child=self.requester_a,
            role=GuardianRole.PRIMARY,
            created_by=self.primary_requesters,
        )
        GuardianRelationship.objects.create(
            family=self.family_requesters,
            guardian=self.primary_requesters,
            child=self.requester_c,
            role=GuardianRole.PRIMARY,
            created_by=self.primary_requesters,
        )
        GuardianRelationship.objects.create(
            family=self.family_target,
            guardian=self.primary_target,
            child=self.target,
            role=GuardianRole.PRIMARY,
            created_by=self.primary_target,
        )

    def _consume_token_worker(
        self,
        *,
        requester_id,
        raw_token,
        barrier: Barrier,
    ):
        close_old_connections()

        try:
            requester = User.objects.get(
                pk=requester_id,
            )

            barrier.wait(timeout=5)

            try:
                contact_request = (
                    create_contact_request_by_token(
                        requester=requester,
                        raw_token=raw_token,
                    )
                )
            except DiscoveryTokenInvalidError:
                return "invalid", None

            return "created", contact_request.pk
        finally:
            close_old_connections()

    def test_token_concurrency_010_same_token_is_consumed_once(
        self,
    ):
        token, raw_token = generate_discovery_token(
            child=self.target,
        )

        barrier = Barrier(2)

        with ThreadPoolExecutor(
            max_workers=2
        ) as executor:
            future_a = executor.submit(
                self._consume_token_worker,
                requester_id=self.requester_a.pk,
                raw_token=raw_token,
                barrier=barrier,
            )
            future_c = executor.submit(
                self._consume_token_worker,
                requester_id=self.requester_c.pk,
                raw_token=raw_token,
                barrier=barrier,
            )

            result_a = future_a.result(timeout=10)
            result_c = future_c.result(timeout=10)

        outcomes = {
            result_a[0],
            result_c[0],
        }

        self.assertEqual(
            outcomes,
            {
                "created",
                "invalid",
            },
        )

        pending_requests = ContactRequest.objects.filter(
            status=ContactRequestStatus.PENDING,
        )

        self.assertEqual(
            pending_requests.count(),
            1,
        )

        contact_request = pending_requests.get()

        self.assertEqual(
            contact_request.target_id,
            self.target.pk,
        )

        self.assertIn(
            contact_request.requester_id,
            {
                self.requester_a.pk,
                self.requester_c.pk,
            },
        )

        approvals = ContactApproval.objects.filter(
            contact_request=contact_request,
        )

        self.assertEqual(
            approvals.count(),
            2,
        )

        token.refresh_from_db()

        self.assertEqual(
            token.status,
            DiscoveryTokenStatus.USED,
        )
        self.assertEqual(
            token.used_by_id,
            contact_request.requester_id,
        )
        self.assertIsNotNone(
            token.used_at,
        )

        self.assertEqual(
            contact_request.discovery_token_id,
            token.pk,
        )

        # El ContactPair creado por la transacción perdedora
        # también debe haber sido revertido.
        self.assertEqual(
            ContactPair.objects.count(),
            1,
        )

class ContactApprovalConcurrencyTests(TransactionTestCase):
    def setUp(self):
        self.primary_a = User.objects.create_adult(
            email="conc-approval-a@example.com",
            alias="conc.approval.a",
            password="SecurePassword123!",
        )
        self.primary_b = User.objects.create_adult(
            email="conc-approval-b@example.com",
            alias="conc.approval.b",
            password="SecurePassword123!",
        )

        self.child_a = User.objects.create_child(
            alias="conc.child.approval.a",
        )
        self.child_b = User.objects.create_child(
            alias="conc.child.approval.b",
        )

        self.family_a = Family.objects.create(
            name="Concurrency Approval Family A",
            created_by=self.primary_a,
        )
        self.family_b = Family.objects.create(
            name="Concurrency Approval Family B",
            created_by=self.primary_b,
        )

        FamilyMembership.objects.create(
            family=self.family_a,
            user=self.primary_a,
        )
        FamilyMembership.objects.create(
            family=self.family_a,
            user=self.child_a,
        )
        FamilyMembership.objects.create(
            family=self.family_b,
            user=self.primary_b,
        )
        FamilyMembership.objects.create(
            family=self.family_b,
            user=self.child_b,
        )

        GuardianRelationship.objects.create(
            family=self.family_a,
            guardian=self.primary_a,
            child=self.child_a,
            role=GuardianRole.PRIMARY,
            created_by=self.primary_a,
        )
        GuardianRelationship.objects.create(
            family=self.family_b,
            guardian=self.primary_b,
            child=self.child_b,
            role=GuardianRole.PRIMARY,
            created_by=self.primary_b,
        )

        self.contact_request = create_contact_request_by_alias(
            requester=self.child_a,
            alias=self.child_b.alias,
        )

        self.approval_a = ContactApproval.objects.get(
            contact_request=self.contact_request,
            child=self.child_a,
        )
        self.approval_b = ContactApproval.objects.get(
            contact_request=self.contact_request,
            child=self.child_b,
        )

    def _approve_worker(
        self,
        *,
        guardian_id,
        approval_id,
        barrier: Barrier,
    ):
        close_old_connections()

        try:
            guardian = User.objects.get(
                pk=guardian_id,
            )

            barrier.wait(timeout=5)

            decide_contact_request(
                guardian=guardian,
                approval_id=approval_id,
                decision=ContactApprovalDecision.APPROVED,
            )

            return "approved"
        finally:
            close_old_connections()

    def test_approval_concurrency_002_both_approvals_create_one_relationship(
        self,
    ):
        barrier = Barrier(2)

        with ThreadPoolExecutor(
            max_workers=2
        ) as executor:
            future_a = executor.submit(
                self._approve_worker,
                guardian_id=self.primary_a.pk,
                approval_id=self.approval_a.pk,
                barrier=barrier,
            )
            future_b = executor.submit(
                self._approve_worker,
                guardian_id=self.primary_b.pk,
                approval_id=self.approval_b.pk,
                barrier=barrier,
            )

            result_a = future_a.result(timeout=10)
            result_b = future_b.result(timeout=10)

        self.assertEqual(result_a, "approved")
        self.assertEqual(result_b, "approved")

        self.contact_request.refresh_from_db()
        self.approval_a.refresh_from_db()
        self.approval_b.refresh_from_db()

        self.assertEqual(
            self.approval_a.decision,
            ContactApprovalDecision.APPROVED,
        )
        self.assertEqual(
            self.approval_b.decision,
            ContactApprovalDecision.APPROVED,
        )

        self.assertEqual(
            self.approval_a.decided_by_id,
            self.primary_a.pk,
        )
        self.assertEqual(
            self.approval_b.decided_by_id,
            self.primary_b.pk,
        )

        self.assertEqual(
            self.contact_request.status,
            ContactRequestStatus.APPROVED,
        )
        self.assertIsNotNone(
            self.contact_request.resolved_at,
        )

        relationships = ContactRelationship.objects.filter(
            pair=self.contact_request.pair,
        )

        self.assertEqual(
            relationships.count(),
            1,
        )

        relationship = relationships.get()

        self.assertEqual(
            relationship.status,
            ContactRelationshipStatus.ACTIVE,
        )
        self.assertEqual(
            relationship.source_request_id,
            self.contact_request.pk,
        )

    def _decision_worker(
        self,
        *,
        guardian_id,
        approval_id,
        decision,
        barrier: Barrier,
    ):
        close_old_connections()

        try:
            guardian = User.objects.get(
                pk=guardian_id,
            )

            barrier.wait(timeout=5)

            try:
                decide_contact_request(
                    guardian=guardian,
                    approval_id=approval_id,
                    decision=decision,
                )
            except ContactDecisionConflictError:
                return "conflict"

            return "decided"
        finally:
            close_old_connections()

    def test_approval_concurrency_003_approve_vs_reject_never_creates_relationship(
        self,
    ):
        barrier = Barrier(2)

        with ThreadPoolExecutor(
            max_workers=2
        ) as executor:
            future_approve = executor.submit(
                self._decision_worker,
                guardian_id=self.primary_a.pk,
                approval_id=self.approval_a.pk,
                decision=ContactApprovalDecision.APPROVED,
                barrier=barrier,
            )

            future_reject = executor.submit(
                self._decision_worker,
                guardian_id=self.primary_b.pk,
                approval_id=self.approval_b.pk,
                decision=ContactApprovalDecision.REJECTED,
                barrier=barrier,
            )

            result_approve = future_approve.result(
                timeout=10
            )
            result_reject = future_reject.result(
                timeout=10
            )

        self.contact_request.refresh_from_db()
        self.approval_a.refresh_from_db()
        self.approval_b.refresh_from_db()

        self.assertEqual(
            result_reject,
            "decided",
        )

        self.assertIn(
            result_approve,
            {
                "decided",
                "conflict",
            },
        )

        self.assertEqual(
            self.approval_b.decision,
            ContactApprovalDecision.REJECTED,
        )

        self.assertIn(
            self.approval_a.decision,
            {
                ContactApprovalDecision.PENDING,
                ContactApprovalDecision.APPROVED,
            },
        )

        self.assertEqual(
            self.contact_request.status,
            ContactRequestStatus.REJECTED,
        )

        self.assertEqual(
            self.contact_request.resolved_by_id,
            self.primary_b.pk,
        )

        self.assertIsNotNone(
            self.contact_request.resolved_at,
        )

        self.assertFalse(
            ContactRelationship.objects.filter(
                pair=self.contact_request.pair,
            ).exists()
        )

    def test_approval_concurrency_004_same_approval_is_decided_once(
        self,
    ):
        barrier = Barrier(2)

        with ThreadPoolExecutor(
            max_workers=2
        ) as executor:
            future_1 = executor.submit(
                self._decision_worker,
                guardian_id=self.primary_a.pk,
                approval_id=self.approval_a.pk,
                decision=ContactApprovalDecision.APPROVED,
                barrier=barrier,
            )
            future_2 = executor.submit(
                self._decision_worker,
                guardian_id=self.primary_a.pk,
                approval_id=self.approval_a.pk,
                decision=ContactApprovalDecision.APPROVED,
                barrier=barrier,
            )

            result_1 = future_1.result(timeout=10)
            result_2 = future_2.result(timeout=10)

        outcomes = [
            result_1,
            result_2,
        ]

        self.assertEqual(
            outcomes.count("decided"),
            1,
        )
        self.assertEqual(
            outcomes.count("conflict"),
            1,
        )

        self.contact_request.refresh_from_db()
        self.approval_a.refresh_from_db()
        self.approval_b.refresh_from_db()

        self.assertEqual(
            self.approval_a.decision,
            ContactApprovalDecision.APPROVED,
        )
        self.assertEqual(
            self.approval_a.decided_by_id,
            self.primary_a.pk,
        )

        self.assertEqual(
            self.approval_b.decision,
            ContactApprovalDecision.PENDING,
        )

        self.assertEqual(
            self.contact_request.status,
            ContactRequestStatus.PENDING,
        )

        self.assertFalse(
            ContactRelationship.objects.filter(
                pair=self.contact_request.pair,
            ).exists()
        )


class ContactCancellationConcurrencyTests(TransactionTestCase):
    def setUp(self):
        self.primary_a = User.objects.create_adult(
            email="cancel-race-a@example.com",
            alias="cancel.race.primary.a",
            password="SecurePassword123!",
        )
        self.primary_b = User.objects.create_adult(
            email="cancel-race-b@example.com",
            alias="cancel.race.primary.b",
            password="SecurePassword123!",
        )

        self.child_a = User.objects.create_child(
            alias="cancel.race.child.a",
        )
        self.child_b = User.objects.create_child(
            alias="cancel.race.child.b",
        )

        self.family_a = Family.objects.create(
            name="Cancel Race Family A",
            created_by=self.primary_a,
        )
        self.family_b = Family.objects.create(
            name="Cancel Race Family B",
            created_by=self.primary_b,
        )

        for family, guardian, child in (
            (self.family_a, self.primary_a, self.child_a),
            (self.family_b, self.primary_b, self.child_b),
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

        self.contact_request = create_contact_request_by_alias(
            requester=self.child_a,
            alias=self.child_b.alias,
        )

        self.approval_a = ContactApproval.objects.get(
            contact_request=self.contact_request,
            child=self.child_a,
        )
        self.approval_b = ContactApproval.objects.get(
            contact_request=self.contact_request,
            child=self.child_b,
        )

    def _transition_worker(
        self,
        *,
        operation,
        actor_id,
        barrier,
        approval_id=None,
        decision=None,
    ):
        close_old_connections()

        try:
            actor = User.objects.get(pk=actor_id)
            barrier.wait(timeout=10)

            try:
                if operation == "cancel":
                    cancel_contact_request(
                        requester=actor,
                        request_id=self.contact_request.pk,
                    )
                else:
                    decide_contact_request(
                        guardian=actor,
                        approval_id=approval_id,
                        decision=decision,
                    )
            except (
                ContactCancellationConflictError,
                ContactDecisionConflictError,
            ):
                return operation, "conflict"

            return operation, "completed"
        finally:
            close_old_connections()

    def _run_race(self, *, approval_id, decision, guardian_id):
        barrier = Barrier(2)

        with ThreadPoolExecutor(max_workers=2) as executor:
            future_cancel = executor.submit(
                self._transition_worker,
                operation="cancel",
                actor_id=self.child_a.pk,
                barrier=barrier,
            )
            future_decision = executor.submit(
                self._transition_worker,
                operation="decision",
                actor_id=guardian_id,
                approval_id=approval_id,
                decision=decision,
                barrier=barrier,
            )

            return (
                future_cancel.result(timeout=20),
                future_decision.result(timeout=20),
            )

    def test_cancel_concurrency_001_cancel_vs_first_approval(self):
        results = self._run_race(
            approval_id=self.approval_a.pk,
            decision=ContactApprovalDecision.APPROVED,
            guardian_id=self.primary_a.pk,
        )

        self.contact_request.refresh_from_db()
        self.approval_a.refresh_from_db()
        self.approval_b.refresh_from_db()

        # La primera aprobación no puede finalizar la request.
        # Por eso la cancelación debe terminar ganando.
        self.assertIn(
            ("cancel", "completed"),
            results,
        )
        self.assertIn(
            results[1],
            {
                ("decision", "completed"),
                ("decision", "conflict"),
            },
        )

        self.assertEqual(
            self.contact_request.status,
            ContactRequestStatus.CANCELLED,
        )
        self.assertEqual(
            self.contact_request.resolved_by_id,
            self.child_a.pk,
        )
        self.assertEqual(
            self.approval_b.decision,
            ContactApprovalDecision.PENDING,
        )
        self.assertFalse(
            ContactRelationship.objects.exists()
        )

        if results[1] == ("decision", "completed"):
            self.assertEqual(
                self.approval_a.decision,
                ContactApprovalDecision.APPROVED,
            )
        else:
            self.assertEqual(
                self.approval_a.decision,
                ContactApprovalDecision.PENDING,
            )

    def test_cancel_concurrency_002_cancel_vs_final_approval(self):
        # A ya aprobó. La aprobación de B sería la transición final.
        decide_contact_request(
            guardian=self.primary_a,
            approval_id=self.approval_a.pk,
            decision=ContactApprovalDecision.APPROVED,
        )

        results = self._run_race(
            approval_id=self.approval_b.pk,
            decision=ContactApprovalDecision.APPROVED,
            guardian_id=self.primary_b.pk,
        )

        self.contact_request.refresh_from_db()
        self.approval_a.refresh_from_db()
        self.approval_b.refresh_from_db()

        self.assertCountEqual(
            [result[1] for result in results],
            ["completed", "conflict"],
        )

        self.assertEqual(
            self.approval_a.decision,
            ContactApprovalDecision.APPROVED,
        )

        if results[0] == ("cancel", "completed"):
            # Ganó la cancelación: la aprobación final no puede
            # crear una relación después de CANCELLED.
            self.assertEqual(
                self.contact_request.status,
                ContactRequestStatus.CANCELLED,
            )
            self.assertEqual(
                self.contact_request.resolved_by_id,
                self.child_a.pk,
            )
            self.assertEqual(
                self.approval_b.decision,
                ContactApprovalDecision.PENDING,
            )
            self.assertFalse(
                ContactRelationship.objects.exists()
            )
        else:
            # Ganó la aprobación final: la cancelación posterior
            # debe fallar porque la request ya es terminal.
            self.assertEqual(
                self.contact_request.status,
                ContactRequestStatus.APPROVED,
            )
            self.assertEqual(
                self.approval_b.decision,
                ContactApprovalDecision.APPROVED,
            )

            relationships = ContactRelationship.objects.filter(
                pair=self.contact_request.pair,
                status=ContactRelationshipStatus.ACTIVE,
            )

            self.assertEqual(relationships.count(), 1)
            self.assertEqual(
                relationships.get().source_request_id,
                self.contact_request.pk,
            )

    def test_cancel_concurrency_003_cancel_vs_reject(self):
        results = self._run_race(
            approval_id=self.approval_b.pk,
            decision=ContactApprovalDecision.REJECTED,
            guardian_id=self.primary_b.pk,
        )

        self.contact_request.refresh_from_db()
        self.approval_a.refresh_from_db()
        self.approval_b.refresh_from_db()

        self.assertCountEqual(
            [result[1] for result in results],
            ["completed", "conflict"],
        )

        self.assertEqual(
            self.approval_a.decision,
            ContactApprovalDecision.PENDING,
        )
        self.assertFalse(
            ContactRelationship.objects.exists()
        )

        if results[0] == ("cancel", "completed"):
            self.assertEqual(
                self.contact_request.status,
                ContactRequestStatus.CANCELLED,
            )
            self.assertEqual(
                self.contact_request.resolved_by_id,
                self.child_a.pk,
            )
            self.assertEqual(
                self.approval_b.decision,
                ContactApprovalDecision.PENDING,
            )
        else:
            self.assertEqual(
                self.contact_request.status,
                ContactRequestStatus.REJECTED,
            )
            self.assertEqual(
                self.contact_request.resolved_by_id,
                self.primary_b.pk,
            )
            self.assertEqual(
                self.approval_b.decision,
                ContactApprovalDecision.REJECTED,
            )


class ContactRevocationConcurrencyTests(TransactionTestCase):
    def setUp(self):
        self.primary_a = User.objects.create_adult(
            email="revoke-race-a@example.com",
            alias="revoke.race.primary.a",
            password="SecurePassword123!",
        )
        self.primary_b = User.objects.create_adult(
            email="revoke-race-b@example.com",
            alias="revoke.race.primary.b",
            password="SecurePassword123!",
        )

        self.child_a = User.objects.create_child(
            alias="revoke.race.child.a",
        )
        self.child_b = User.objects.create_child(
            alias="revoke.race.child.b",
        )

        self.family_a = Family.objects.create(
            name="Revoke Race Family A",
            created_by=self.primary_a,
        )
        self.family_b = Family.objects.create(
            name="Revoke Race Family B",
            created_by=self.primary_b,
        )

        for family, guardian, child in (
            (self.family_a, self.primary_a, self.child_a),
            (self.family_b, self.primary_b, self.child_b),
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

        self.contact_request = create_contact_request_by_alias(
            requester=self.child_a,
            alias=self.child_b.alias,
        )

        for guardian, child in (
            (self.primary_a, self.child_a),
            (self.primary_b, self.child_b),
        ):
            approval = ContactApproval.objects.get(
                contact_request=self.contact_request,
                child=child,
            )
            decide_contact_request(
                guardian=guardian,
                approval_id=approval.pk,
                decision=ContactApprovalDecision.APPROVED,
            )

        self.relationship = ContactRelationship.objects.get(
            source_request=self.contact_request,
        )

    def _revoke_worker(
        self,
        *,
        guardian_id,
        barrier: Barrier,
    ):
        close_old_connections()

        try:
            guardian = User.objects.get(pk=guardian_id)

            barrier.wait(timeout=10)

            try:
                relationship = revoke_contact_relationship(
                    guardian=guardian,
                    relationship_id=self.relationship.pk,
                )
            except ContactRevocationConflictError:
                return "conflict", guardian_id, None

            return (
                "completed",
                guardian_id,
                relationship.revoked_at,
            )
        finally:
            close_old_connections()

    def test_revoke_concurrency_001_two_primaries_revoke_once(self):
        barrier = Barrier(2)

        with ThreadPoolExecutor(max_workers=2) as executor:
            future_a = executor.submit(
                self._revoke_worker,
                guardian_id=self.primary_a.pk,
                barrier=barrier,
            )
            future_b = executor.submit(
                self._revoke_worker,
                guardian_id=self.primary_b.pk,
                barrier=barrier,
            )

            result_a = future_a.result(timeout=20)
            result_b = future_b.result(timeout=20)

        results = [result_a, result_b]

        self.assertCountEqual(
            [result[0] for result in results],
            ["completed", "conflict"],
        )

        winner = next(
            result
            for result in results
            if result[0] == "completed"
        )

        self.relationship.refresh_from_db()
        self.contact_request.refresh_from_db()

        self.assertEqual(
            self.relationship.status,
            ContactRelationshipStatus.REVOKED,
        )
        self.assertEqual(
            self.relationship.revoked_by_id,
            winner[1],
        )
        self.assertEqual(
            self.relationship.revoked_at,
            winner[2],
        )
        self.assertIsNotNone(
            self.relationship.revoked_at,
        )

        # La relación histórica sigue siendo una sola.
        relationships = ContactRelationship.objects.filter(
            pair=self.contact_request.pair,
        )

        self.assertEqual(relationships.count(), 1)
        self.assertEqual(
            relationships.get().source_request_id,
            self.contact_request.pk,
        )

        # Revocar no modifica la solicitud que originó la relación.
        self.assertEqual(
            self.contact_request.status,
            ContactRequestStatus.APPROVED,
        )
        self.assertEqual(
            ContactApproval.objects.filter(
                contact_request=self.contact_request,
                decision=ContactApprovalDecision.APPROVED,
            ).count(),
            2,
        )

        # Un intento posterior tampoco puede sobrescribir el
        # actor ni el timestamp de la transición ganadora.
        loser_id = next(
            result[1]
            for result in results
            if result[0] == "conflict"
        )

        with self.assertRaises(ContactRevocationConflictError):
            revoke_contact_relationship(
                guardian=User.objects.get(pk=loser_id),
                relationship_id=self.relationship.pk,
            )

        self.relationship.refresh_from_db()

        self.assertEqual(
            self.relationship.revoked_by_id,
            winner[1],
        )
        self.assertEqual(
            self.relationship.revoked_at,
            winner[2],
        )


class ContactBlockConcurrencyTests(TransactionTestCase):
    def setUp(self):
        # Reutilizamos el fixture que crea dos familias, dos PRIMARY,
        # dos CHILD y una ContactRelationship ACTIVE aprobada.
        ContactRevocationConcurrencyTests.setUp(self)

    def _block_worker(
        self,
        *,
        blocker_id,
        reason,
        barrier,
    ):
        close_old_connections()

        try:
            blocker = User.objects.get(pk=blocker_id)
            barrier.wait(timeout=10)

            try:
                block = block_contact(
                    blocker=blocker,
                    relationship_id=self.relationship.pk,
                    reason=reason,
                )
            except ContactBlockConflictError:
                return "conflict", blocker_id, None, None

            return (
                "completed",
                blocker_id,
                block.pk,
                block.reason,
            )
        finally:
            close_old_connections()

    def test_block_concurrency_001_same_direction_creates_once(self):
        barrier = Barrier(2)

        with ThreadPoolExecutor(max_workers=2) as executor:
            future_a = executor.submit(
                self._block_worker,
                blocker_id=self.child_a.pk,
                reason=ContactBlockReason.UNCOMFORTABLE,
                barrier=barrier,
            )
            future_b = executor.submit(
                self._block_worker,
                blocker_id=self.child_a.pk,
                reason=ContactBlockReason.NO_LONGER_WANT_CONTACT,
                barrier=barrier,
            )

            result_a = future_a.result(timeout=20)
            result_b = future_b.result(timeout=20)

        results = [result_a, result_b]

        self.assertCountEqual(
            [result[0] for result in results],
            ["completed", "conflict"],
        )

        winner = next(
            result
            for result in results
            if result[0] == "completed"
        )

        blocks = ContactBlock.objects.filter(
            pair=self.relationship.pair,
            blocker=self.child_a,
            blocked=self.child_b,
            status=ContactBlockStatus.ACTIVE,
        )

        self.assertEqual(blocks.count(), 1)

        block = blocks.get()

        self.assertEqual(block.pk, winner[2])
        self.assertEqual(block.reason, winner[3])
        self.assertEqual(
            block.origin_relationship_id,
            self.relationship.pk,
        )
        self.assertIsNone(block.resolved_by_id)
        self.assertIsNone(block.resolved_at)

        # La operación perdedora no debe sobrescribir el motivo.
        self.assertIn(
            block.reason,
            {
                ContactBlockReason.UNCOMFORTABLE,
                ContactBlockReason.NO_LONGER_WANT_CONTACT,
            },
        )

        self.relationship.refresh_from_db()
        self.contact_request.refresh_from_db()

        self.assertEqual(
            self.relationship.status,
            ContactRelationshipStatus.ACTIVE,
        )
        self.assertEqual(
            self.contact_request.status,
            ContactRequestStatus.APPROVED,
        )

    def test_block_concurrency_002_reciprocal_blocks_both_succeed(self):
        barrier = Barrier(2)

        with ThreadPoolExecutor(max_workers=2) as executor:
            future_a = executor.submit(
                self._block_worker,
                blocker_id=self.child_a.pk,
                reason=ContactBlockReason.UNCOMFORTABLE,
                barrier=barrier,
            )
            future_b = executor.submit(
                self._block_worker,
                blocker_id=self.child_b.pk,
                reason=ContactBlockReason.NO_LONGER_WANT_CONTACT,
                barrier=barrier,
            )

            result_a = future_a.result(timeout=20)
            result_b = future_b.result(timeout=20)

        self.assertEqual(result_a[0], "completed")
        self.assertEqual(result_b[0], "completed")

        blocks = ContactBlock.objects.filter(
            pair=self.relationship.pair,
            status=ContactBlockStatus.ACTIVE,
        )

        self.assertEqual(blocks.count(), 2)

        block_a = blocks.get(
            blocker=self.child_a,
            blocked=self.child_b,
        )
        block_b = blocks.get(
            blocker=self.child_b,
            blocked=self.child_a,
        )

        self.assertNotEqual(block_a.pk, block_b.pk)
        self.assertEqual(block_a.pk, result_a[2])
        self.assertEqual(block_b.pk, result_b[2])

        self.assertEqual(
            block_a.reason,
            ContactBlockReason.UNCOMFORTABLE,
        )
        self.assertEqual(
            block_b.reason,
            ContactBlockReason.NO_LONGER_WANT_CONTACT,
        )

        for block in (block_a, block_b):
            self.assertEqual(
                block.origin_relationship_id,
                self.relationship.pk,
            )
            self.assertIsNone(block.resolved_by_id)
            self.assertIsNone(block.resolved_at)

        self.relationship.refresh_from_db()
        self.contact_request.refresh_from_db()

        self.assertEqual(
            self.relationship.status,
            ContactRelationshipStatus.ACTIVE,
        )
        self.assertEqual(
            self.contact_request.status,
            ContactRequestStatus.APPROVED,
        )

    def _revoke_during_block_worker(
        self,
        *,
        guardian_id,
        barrier,
    ):
        close_old_connections()

        try:
            guardian = User.objects.get(pk=guardian_id)
            barrier.wait(timeout=10)

            relationship = revoke_contact_relationship(
                guardian=guardian,
                relationship_id=self.relationship.pk,
            )

            return (
                "completed",
                guardian_id,
                relationship.revoked_at,
            )
        finally:
            close_old_connections()

    def test_block_concurrency_003_block_vs_revoke(self):
        barrier = Barrier(2)

        with ThreadPoolExecutor(max_workers=2) as executor:
            future_block = executor.submit(
                self._block_worker,
                blocker_id=self.child_a.pk,
                reason=ContactBlockReason.UNCOMFORTABLE,
                barrier=barrier,
            )
            future_revoke = executor.submit(
                self._revoke_during_block_worker,
                guardian_id=self.primary_b.pk,
                barrier=barrier,
            )

            block_result = future_block.result(timeout=20)
            revoke_result = future_revoke.result(timeout=20)

        self.relationship.refresh_from_db()
        self.contact_request.refresh_from_db()

        # La revocación debe completarse en cualquiera de los
        # dos órdenes posibles.
        self.assertEqual(revoke_result[0], "completed")
        self.assertEqual(
            self.relationship.status,
            ContactRelationshipStatus.REVOKED,
        )
        self.assertEqual(
            self.relationship.revoked_by_id,
            self.primary_b.pk,
        )
        self.assertEqual(
            self.relationship.revoked_at,
            revoke_result[2],
        )

        blocks = ContactBlock.objects.filter(
            pair=self.relationship.pair,
        )

        if block_result[0] == "completed":
            # El bloqueo ganó primero. La revocación posterior
            # debe conservarlo como medida de protección.
            self.assertEqual(blocks.count(), 1)

            block = blocks.get()

            self.assertEqual(block.pk, block_result[2])
            self.assertEqual(
                block.status,
                ContactBlockStatus.ACTIVE,
            )
            self.assertEqual(
                block.blocker_id,
                self.child_a.pk,
            )
            self.assertEqual(
                block.blocked_id,
                self.child_b.pk,
            )
            self.assertEqual(
                block.origin_relationship_id,
                self.relationship.pk,
            )
            self.assertEqual(
                block.reason,
                ContactBlockReason.UNCOMFORTABLE,
            )
            self.assertIsNone(block.resolved_by_id)
            self.assertIsNone(block.resolved_at)

        else:
            # La revocación ganó primero. No se puede crear
            # un bloqueo nuevo sobre una relación REVOKED.
            self.assertEqual(block_result[0], "conflict")
            self.assertFalse(blocks.exists())

        # Ninguna transición modifica la solicitud aprobada
        # ni sus dos decisiones parentales.
        self.assertEqual(
            self.contact_request.status,
            ContactRequestStatus.APPROVED,
        )
        self.assertEqual(
            ContactApproval.objects.filter(
                contact_request=self.contact_request,
                decision=ContactApprovalDecision.APPROVED,
            ).count(),
            2,
        )

        # Una vez revocada, la relación no admite un bloqueo
        # nuevo, independientemente de quién ganó la carrera.
        with self.assertRaises(ContactBlockConflictError):
            block_contact(
                blocker=User.objects.get(pk=self.child_b.pk),
                relationship_id=self.relationship.pk,
                reason=ContactBlockReason.OTHER,
            )


class ContactBlockResolutionConcurrencyTests(TransactionTestCase):
    def setUp(self):
        # Reutilizamos el fixture de revocación: dos familias,
        # dos PRIMARY, dos CHILD y una relación aprobada.
        ContactRevocationConcurrencyTests.setUp(self)

        self.block = block_contact(
            blocker=self.child_a,
            relationship_id=self.relationship.pk,
            reason=ContactBlockReason.UNCOMFORTABLE,
        )

    def _resolve_worker(self, *, guardian_id, barrier):
        close_old_connections()

        try:
            guardian = User.objects.get(pk=guardian_id)
            barrier.wait(timeout=10)

            try:
                block = resolve_contact_block(
                    guardian=guardian,
                    block_id=self.block.pk,
                )
            except ContactBlockResolutionConflictError:
                return "conflict", guardian_id, None

            return (
                "completed",
                guardian_id,
                block.resolved_at,
            )
        finally:
            close_old_connections()

    def test_resolve_concurrency_001_same_block_resolves_once(self):
        barrier = Barrier(2)

        with ThreadPoolExecutor(max_workers=2) as executor:
            future_a = executor.submit(
                self._resolve_worker,
                guardian_id=self.primary_a.pk,
                barrier=barrier,
            )
            future_b = executor.submit(
                self._resolve_worker,
                guardian_id=self.primary_a.pk,
                barrier=barrier,
            )

            results = [
                future_a.result(timeout=20),
                future_b.result(timeout=20),
            ]

        self.assertCountEqual(
            [result[0] for result in results],
            ["completed", "conflict"],
        )

        winner = next(
            result
            for result in results
            if result[0] == "completed"
        )

        self.block.refresh_from_db()
        self.relationship.refresh_from_db()
        self.contact_request.refresh_from_db()

        self.assertEqual(
            self.block.status,
            ContactBlockStatus.RESOLVED,
        )
        self.assertEqual(
            self.block.resolved_by_id,
            winner[1],
        )
        self.assertEqual(
            self.block.resolved_at,
            winner[2],
        )
        self.assertIsNotNone(self.block.resolved_at)

        # La resolución conserva el registro y su motivo.
        self.assertEqual(
            ContactBlock.objects.filter(
                pair=self.relationship.pair,
            ).count(),
            1,
        )
        self.assertEqual(
            self.block.reason,
            ContactBlockReason.UNCOMFORTABLE,
        )
        self.assertEqual(
            self.block.origin_relationship_id,
            self.relationship.pk,
        )

        # No modifica la relación ni la solicitud aprobada.
        self.assertEqual(
            self.relationship.status,
            ContactRelationshipStatus.ACTIVE,
        )
        self.assertEqual(
            self.contact_request.status,
            ContactRequestStatus.APPROVED,
        )

        # Un intento posterior tampoco puede sobrescribir
        # los metadatos de la transición ganadora.
        with self.assertRaises(
            ContactBlockResolutionConflictError
        ):
            resolve_contact_block(
                guardian=self.primary_a,
                block_id=self.block.pk,
            )

        self.block.refresh_from_db()

        self.assertEqual(
            self.block.resolved_by_id,
            winner[1],
        )
        self.assertEqual(
            self.block.resolved_at,
            winner[2],
        )

    def test_resolve_concurrency_002_resolve_vs_new_block(self):
        barrier = Barrier(2)

        original_block_id = self.block.pk
        original_reason = self.block.reason
        original_created_at = self.block.created_at

        with ThreadPoolExecutor(max_workers=2) as executor:
            future_resolve = executor.submit(
                self._resolve_worker,
                guardian_id=self.primary_a.pk,
                barrier=barrier,
            )
            future_block = executor.submit(
                ContactBlockConcurrencyTests._block_worker,
                self,
                blocker_id=self.child_a.pk,
                reason=ContactBlockReason.NO_LONGER_WANT_CONTACT,
                barrier=barrier,
            )

            resolve_result = future_resolve.result(timeout=20)
            block_result = future_block.result(timeout=20)

        self.block.refresh_from_db()
        self.relationship.refresh_from_db()
        self.contact_request.refresh_from_db()

        # La resolución debe completarse en ambos órdenes.
        self.assertEqual(resolve_result[0], "completed")
        self.assertEqual(
            self.block.status,
            ContactBlockStatus.RESOLVED,
        )
        self.assertEqual(
            self.block.resolved_by_id,
            self.primary_a.pk,
        )
        self.assertEqual(
            self.block.resolved_at,
            resolve_result[2],
        )

        # El bloqueo original conserva su identidad e historial.
        self.assertEqual(self.block.pk, original_block_id)
        self.assertEqual(self.block.reason, original_reason)
        self.assertEqual(
            self.block.created_at,
            original_created_at,
        )
        self.assertEqual(
            self.block.origin_relationship_id,
            self.relationship.pk,
        )

        active_blocks = ContactBlock.objects.filter(
            pair=self.relationship.pair,
            blocker=self.child_a,
            blocked=self.child_b,
            status=ContactBlockStatus.ACTIVE,
        )

        if block_result[0] == "completed":
            # La resolución ganó primero: el CHILD pudo crear
            # un nuevo bloqueo, sin reutilizar el registro anterior.
            self.assertEqual(active_blocks.count(), 1)

            new_block = active_blocks.get()

            self.assertNotEqual(new_block.pk, original_block_id)
            self.assertEqual(new_block.pk, block_result[2])
            self.assertEqual(
                new_block.reason,
                ContactBlockReason.NO_LONGER_WANT_CONTACT,
            )
            self.assertEqual(
                new_block.origin_relationship_id,
                self.relationship.pk,
            )
            self.assertIsNone(new_block.resolved_by_id)
            self.assertIsNone(new_block.resolved_at)

            self.assertEqual(
                ContactBlock.objects.filter(
                    pair=self.relationship.pair,
                ).count(),
                2,
            )

        else:
            # El intento de bloqueo ganó el acceso al par
            # mientras el bloqueo anterior seguía ACTIVE.
            # Debe recibir conflicto y no crear otro registro.
            self.assertEqual(block_result[0], "conflict")
            self.assertFalse(active_blocks.exists())

            self.assertEqual(
                ContactBlock.objects.filter(
                    pair=self.relationship.pair,
                ).count(),
                1,
            )

        # Nunca puede haber dos bloqueos activos en la
        # misma dirección, independientemente del orden.
        self.assertLessEqual(active_blocks.count(), 1)

        # Resolver o volver a bloquear no altera la relación
        # ni la solicitud y sus aprobaciones.
        self.assertEqual(
            self.relationship.status,
            ContactRelationshipStatus.ACTIVE,
        )
        self.assertEqual(
            self.contact_request.status,
            ContactRequestStatus.APPROVED,
        )
        self.assertEqual(
            ContactApproval.objects.filter(
                contact_request=self.contact_request,
                decision=ContactApprovalDecision.APPROVED,
            ).count(),
            2,
        )
