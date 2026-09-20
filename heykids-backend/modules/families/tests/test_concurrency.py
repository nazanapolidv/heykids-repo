from datetime import date
from threading import Barrier, Lock, Thread

from django.db import close_old_connections
from django.test import TransactionTestCase

from modules.accounts.models import User
from modules.accounts.services import register_adult
from modules.families.exceptions import (
    GuardianInvitationAcceptanceConflictError,
    GuardianInvitationNotPendingError,
    PrimaryGuardianRequiredError,
    FamilyHasActiveChildrenError,
    FamilyNotActiveError,
    FamilyDomainError,
)
from modules.families.models import (
    Family,
    FamilyMembership,
    GuardianInvitation,
    GuardianRelationship,
    InvitationStatus,
    MembershipStatus,
    RelationshipStatus,
    GuardianRole,
    FamilyStatus,
)
from modules.families.services import (
    accept_guardian_invitation,
    create_child_in_family,
    create_family,
    create_guardian_invitation,
    transfer_primary_guardian,
    archive_family,
    revoke_secondary_guardian,
)


class GuardianInvitationConcurrencyTests(TransactionTestCase):
    PASSWORD = "StrongPass-8472!x"
    PIN = "482731"

    def setUp(self):
        self.primary = register_adult(
            email="conc.accept.primary@example.com",
            alias="conc.accept.primary",
            password=self.PASSWORD,
        )

        self.invitee = register_adult(
            email="conc.accept.invitee@example.com",
            alias="conc.accept.invitee",
            password=self.PASSWORD,
        )

        self.family = create_family(
            creator=self.primary,
            name="Family CONC Accept",
        )

        self.child = create_child_in_family(
            family=self.family,
            actor=self.primary,
            alias="conc.accept.child",
            birth_date=date(2015, 6, 15),
            pin=self.PIN,
        )

        self.invitation = create_guardian_invitation(
            family=self.family,
            child=self.child,
            actor=self.primary,
            invitee_email=self.invitee.email,
        )

    def test_double_acceptance_produces_single_effective_transition(self):
        barrier = Barrier(2)
        result_lock = Lock()
        outcomes = []

        invitation_id = self.invitation.id
        invitee_id = self.invitee.id

        def worker():
            close_old_connections()

            try:
                invitation = GuardianInvitation.objects.get(
                    pk=invitation_id,
                )

                invitee = User.objects.get(
                    pk=invitee_id,
                )

                barrier.wait(timeout=10)

                relationship = accept_guardian_invitation(
                    invitation=invitation,
                    actor=invitee,
                )

                with result_lock:
                    outcomes.append(
                        (
                            "accepted",
                            str(relationship.id),
                        )
                    )

            except (
                GuardianInvitationNotPendingError,
                GuardianInvitationAcceptanceConflictError,
            ) as exc:
                with result_lock:
                    outcomes.append(
                        (
                            "conflict",
                            exc.__class__.__name__,
                        )
                    )

            except Exception as exc:
                with result_lock:
                    outcomes.append(
                        (
                            "unexpected",
                            repr(exc),
                        )
                    )

            finally:
                close_old_connections()

        first = Thread(target=worker)
        second = Thread(target=worker)

        first.start()
        second.start()

        first.join(timeout=20)
        second.join(timeout=20)

        self.assertFalse(
            first.is_alive(),
            "El primer thread quedó bloqueado.",
        )

        self.assertFalse(
            second.is_alive(),
            "El segundo thread quedó bloqueado.",
        )

        self.assertEqual(
            len(outcomes),
            2,
            outcomes,
        )

        accepted = [
            outcome
            for outcome in outcomes
            if outcome[0] == "accepted"
        ]

        conflicts = [
            outcome
            for outcome in outcomes
            if outcome[0] == "conflict"
        ]

        unexpected = [
            outcome
            for outcome in outcomes
            if outcome[0] == "unexpected"
        ]

        self.assertEqual(
            unexpected,
            [],
            outcomes,
        )

        self.assertEqual(
            len(accepted),
            1,
            outcomes,
        )

        self.assertEqual(
            len(conflicts),
            1,
            outcomes,
        )

        self.invitation.refresh_from_db()

        self.assertEqual(
            self.invitation.status,
            InvitationStatus.ACCEPTED,
        )

        self.assertEqual(
            FamilyMembership.objects.filter(
                family=self.family,
                user=self.invitee,
                status=MembershipStatus.ACTIVE,
            ).count(),
            1,
        )

        self.assertEqual(
            GuardianRelationship.objects.filter(
                family=self.family,
                child=self.child,
                guardian=self.invitee,
                status=RelationshipStatus.ACTIVE,
            ).count(),
            1,
        )

class PrimaryTransferConcurrencyTests(TransactionTestCase):
    PASSWORD = "StrongPass-8472!x"
    PIN = "482731"

    def setUp(self):
        self.primary = register_adult(
            email="conc.transfer.primary@example.com",
            alias="conc.transfer.primary",
            password=self.PASSWORD,
        )

        self.secondary_one = register_adult(
            email="conc.transfer.one@example.com",
            alias="conc.transfer.one",
            password=self.PASSWORD,
        )

        self.secondary_two = register_adult(
            email="conc.transfer.two@example.com",
            alias="conc.transfer.two",
            password=self.PASSWORD,
        )

        self.family = create_family(
            creator=self.primary,
            name="Family CONC Transfer",
        )

        self.child = create_child_in_family(
            family=self.family,
            actor=self.primary,
            alias="conc.transfer.child",
            birth_date=date(2015, 6, 15),
            pin=self.PIN,
        )

        FamilyMembership.objects.create(
            family=self.family,
            user=self.secondary_one,
            status=MembershipStatus.ACTIVE,
        )

        FamilyMembership.objects.create(
            family=self.family,
            user=self.secondary_two,
            status=MembershipStatus.ACTIVE,
        )

        self.relationship_one = GuardianRelationship.objects.create(
            family=self.family,
            guardian=self.secondary_one,
            child=self.child,
            role=GuardianRole.SECONDARY,
            status=RelationshipStatus.ACTIVE,
            created_by=self.primary,
        )

        self.relationship_two = GuardianRelationship.objects.create(
            family=self.family,
            guardian=self.secondary_two,
            child=self.child,
            role=GuardianRole.SECONDARY,
            status=RelationshipStatus.ACTIVE,
            created_by=self.primary,
        )

    def test_concurrent_primary_transfers_leave_exactly_one_primary(self):
        barrier = Barrier(2)
        result_lock = Lock()
        outcomes = []

        family_id = self.family.id
        child_id = self.child.id
        primary_id = self.primary.id

        target_ids = [
            self.relationship_one.id,
            self.relationship_two.id,
        ]

        def worker(target_relationship_id):
            close_old_connections()

            try:
                family = Family.objects.get(
                    pk=family_id,
                )

                child = User.objects.get(
                    pk=child_id,
                )

                actor = User.objects.get(
                    pk=primary_id,
                )

                target = GuardianRelationship.objects.get(
                    pk=target_relationship_id,
                )

                barrier.wait(timeout=10)

                transfer_primary_guardian(
                    family=family,
                    child=child,
                    actor=actor,
                    target_relationship=target,
                )

                with result_lock:
                    outcomes.append(
                        (
                            "transferred",
                            str(target_relationship_id),
                        )
                    )

            except PrimaryGuardianRequiredError as exc:
                with result_lock:
                    outcomes.append(
                        (
                            "denied",
                            exc.__class__.__name__,
                        )
                    )

            except Exception as exc:
                with result_lock:
                    outcomes.append(
                        (
                            "unexpected",
                            repr(exc),
                        )
                    )

            finally:
                close_old_connections()

        first = Thread(
            target=worker,
            args=(target_ids[0],),
        )

        second = Thread(
            target=worker,
            args=(target_ids[1],),
        )

        first.start()
        second.start()

        first.join(timeout=20)
        second.join(timeout=20)

        self.assertFalse(
            first.is_alive(),
            "El primer thread quedó bloqueado.",
        )

        self.assertFalse(
            second.is_alive(),
            "El segundo thread quedó bloqueado.",
        )

        self.assertEqual(
            len(outcomes),
            2,
            outcomes,
        )

        unexpected = [
            outcome
            for outcome in outcomes
            if outcome[0] == "unexpected"
        ]

        transferred = [
            outcome
            for outcome in outcomes
            if outcome[0] == "transferred"
        ]

        denied = [
            outcome
            for outcome in outcomes
            if outcome[0] == "denied"
        ]

        self.assertEqual(
            unexpected,
            [],
            outcomes,
        )

        self.assertEqual(
            len(transferred),
            1,
            outcomes,
        )

        self.assertEqual(
            len(denied),
            1,
            outcomes,
        )

        active_primary_relationships = (
            GuardianRelationship.objects.filter(
                family=self.family,
                child=self.child,
                role=GuardianRole.PRIMARY,
                status=RelationshipStatus.ACTIVE,
            )
        )

        self.assertEqual(
            active_primary_relationships.count(),
            1,
        )

        resulting_primary = (
            active_primary_relationships.get()
        )

        self.assertIn(
            resulting_primary.guardian_id,
            {
                self.secondary_one.id,
                self.secondary_two.id,
            },
        )

class ArchiveCreateChildConcurrencyTests(TransactionTestCase):
    PASSWORD = "StrongPass-8472!x"
    PIN = "482731"

    def setUp(self):
        self.creator = register_adult(
            email="conc.archive.creator@example.com",
            alias="conc.archive.creator",
            password=self.PASSWORD,
        )

        self.family = create_family(
            creator=self.creator,
            name="Family CONC Archive",
        )

    def test_archive_and_create_child_cannot_leave_archived_family_with_active_child(
        self,
    ):
        barrier = Barrier(2)
        result_lock = Lock()
        outcomes = []

        family_id = self.family.id
        creator_id = self.creator.id

        def archive_worker():
            close_old_connections()

            try:
                family = Family.objects.get(
                    pk=family_id,
                )

                actor = User.objects.get(
                    pk=creator_id,
                )

                barrier.wait(timeout=10)

                archive_family(
                    family=family,
                    actor=actor,
                )

                with result_lock:
                    outcomes.append(
                        (
                            "archive",
                            "success",
                        )
                    )

            except FamilyHasActiveChildrenError as exc:
                with result_lock:
                    outcomes.append(
                        (
                            "archive",
                            "conflict",
                            exc.__class__.__name__,
                        )
                    )

            except Exception as exc:
                with result_lock:
                    outcomes.append(
                        (
                            "archive",
                            "unexpected",
                            repr(exc),
                        )
                    )

            finally:
                close_old_connections()

        def create_worker():
            close_old_connections()

            try:
                family = Family.objects.get(
                    pk=family_id,
                )

                actor = User.objects.get(
                    pk=creator_id,
                )

                barrier.wait(timeout=10)

                child = create_child_in_family(
                    family=family,
                    actor=actor,
                    alias="conc.archive.child",
                    birth_date=date(2015, 6, 15),
                    pin=self.PIN,
                )

                with result_lock:
                    outcomes.append(
                        (
                            "create",
                            "success",
                            str(child.id),
                        )
                    )

            except FamilyNotActiveError as exc:
                with result_lock:
                    outcomes.append(
                        (
                            "create",
                            "conflict",
                            exc.__class__.__name__,
                        )
                    )

            except Exception as exc:
                with result_lock:
                    outcomes.append(
                        (
                            "create",
                            "unexpected",
                            repr(exc),
                        )
                    )

            finally:
                close_old_connections()

        first = Thread(
            target=archive_worker,
        )

        second = Thread(
            target=create_worker,
        )

        first.start()
        second.start()

        first.join(timeout=20)
        second.join(timeout=20)

        self.assertFalse(
            first.is_alive(),
            "El thread de archive quedó bloqueado.",
        )

        self.assertFalse(
            second.is_alive(),
            "El thread de create CHILD quedó bloqueado.",
        )

        self.assertEqual(
            len(outcomes),
            2,
            outcomes,
        )

        unexpected = [
            outcome
            for outcome in outcomes
            if outcome[1] == "unexpected"
        ]

        self.assertEqual(
            unexpected,
            [],
            outcomes,
        )

        successes = [
            outcome
            for outcome in outcomes
            if outcome[1] == "success"
        ]

        conflicts = [
            outcome
            for outcome in outcomes
            if outcome[1] == "conflict"
        ]

        self.assertEqual(
            len(successes),
            1,
            outcomes,
        )

        self.assertEqual(
            len(conflicts),
            1,
            outcomes,
        )

        self.family.refresh_from_db()

        active_children = FamilyMembership.objects.filter(
            family=self.family,
            user__user_type="CHILD",
            status=MembershipStatus.ACTIVE,
        ).count()

        if self.family.status == FamilyStatus.ARCHIVED:
            self.assertEqual(
                active_children,
                0,
                "Una Family ARCHIVED no puede conservar un CHILD ACTIVE.",
            )

        else:
            self.assertEqual(
                self.family.status,
                FamilyStatus.ACTIVE,
            )

            self.assertEqual(
                active_children,
                1,
            )

class GuardianRevocationConcurrencyTests(TransactionTestCase):
    PASSWORD = "StrongPass-8472!x"
    PIN = "482731"

    def setUp(self):
        self.primary = register_adult(
            email="conc.revoke.primary@example.com",
            alias="conc.revoke.primary",
            password=self.PASSWORD,
        )

        self.secondary = register_adult(
            email="conc.revoke.secondary@example.com",
            alias="conc.revoke.secondary",
            password=self.PASSWORD,
        )

        self.family = create_family(
            creator=self.primary,
            name="Family CONC Revoke",
        )

        self.child = create_child_in_family(
            family=self.family,
            actor=self.primary,
            alias="conc.revoke.child",
            birth_date=date(2015, 6, 15),
            pin=self.PIN,
        )

        self.secondary_membership = (
            FamilyMembership.objects.create(
                family=self.family,
                user=self.secondary,
                status=MembershipStatus.ACTIVE,
            )
        )

        self.relationship = (
            GuardianRelationship.objects.create(
                family=self.family,
                guardian=self.secondary,
                child=self.child,
                role=GuardianRole.SECONDARY,
                status=RelationshipStatus.ACTIVE,
                created_by=self.primary,
            )
        )
        _add_continuity_replacement(
            family=self.family, child=self.child, creator=self.primary,
            label="conc_revoke",
        )


    def test_concurrent_revocations_produce_single_effective_transition(
        self,
    ):
        barrier = Barrier(2)
        result_lock = Lock()
        outcomes = []

        family_id = self.family.id
        child_id = self.child.id
        primary_id = self.primary.id
        relationship_id = self.relationship.id

        def worker():
            close_old_connections()

            try:
                family = Family.objects.get(
                    pk=family_id,
                )

                child = User.objects.get(
                    pk=child_id,
                )

                actor = User.objects.get(
                    pk=primary_id,
                )

                relationship = GuardianRelationship.objects.get(
                    pk=relationship_id,
                )

                barrier.wait(timeout=10)

                revoke_secondary_guardian(
                    family=family,
                    child=child,
                    actor=actor,
                    relationship=relationship,
                )

                with result_lock:
                    outcomes.append(
                        (
                            "revoked",
                            str(relationship_id),
                        )
                    )

            except FamilyDomainError as exc:
                with result_lock:
                    outcomes.append(
                        (
                            "conflict",
                            exc.__class__.__name__,
                        )
                    )

            except Exception as exc:
                with result_lock:
                    outcomes.append(
                        (
                            "unexpected",
                            repr(exc),
                        )
                    )

            finally:
                close_old_connections()

        first = Thread(target=worker)
        second = Thread(target=worker)

        first.start()
        second.start()

        first.join(timeout=20)
        second.join(timeout=20)

        self.assertFalse(
            first.is_alive(),
            "El primer thread quedó bloqueado.",
        )

        self.assertFalse(
            second.is_alive(),
            "El segundo thread quedó bloqueado.",
        )

        self.assertEqual(
            len(outcomes),
            2,
            outcomes,
        )

        revoked = [
            outcome
            for outcome in outcomes
            if outcome[0] == "revoked"
        ]

        conflicts = [
            outcome
            for outcome in outcomes
            if outcome[0] == "conflict"
        ]

        unexpected = [
            outcome
            for outcome in outcomes
            if outcome[0] == "unexpected"
        ]

        self.assertEqual(
            unexpected,
            [],
            outcomes,
        )

        self.assertEqual(
            len(revoked),
            1,
            outcomes,
        )

        self.assertEqual(
            len(conflicts),
            1,
            outcomes,
        )

        self.relationship.refresh_from_db()
        self.secondary_membership.refresh_from_db()

        self.assertEqual(
            self.relationship.status,
            RelationshipStatus.REVOKED,
        )

        self.assertEqual(
            self.relationship.revoked_by,
            self.primary,
        )

        self.assertIsNotNone(
            self.relationship.revoked_at,
        )

        self.assertEqual(
            self.secondary_membership.status,
            MembershipStatus.REMOVED,
        )

        self.assertEqual(
            GuardianRelationship.objects.filter(
                pk=self.relationship.pk,
            ).count(),
            1,
        )

def _add_continuity_replacement(*, family, child, creator, label):
    """Tercer tutor distinto para los casos LEGACY donde la salida sigue permitida."""
    from hashlib import sha256
    label_key = sha256(label.encode("utf-8")).hexdigest()[:14]
    replacement = register_adult(
        email=f"continuity.{label_key}@example.com",
        alias=f"continuity.{label_key}",
        password="StrongPass-8472!x",
    )
    FamilyMembership.objects.create(
        family=family, user=replacement, status=MembershipStatus.ACTIVE,
    )
    return GuardianRelationship.objects.create(
        family=family, child=child, guardian=replacement,
        role=GuardianRole.SECONDARY, status=RelationshipStatus.ACTIVE,
        created_by=creator,
    )
