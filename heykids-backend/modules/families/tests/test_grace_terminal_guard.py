"""Database integrity regression tests for PGQA-INC-002."""

import uuid
from datetime import timedelta

from django.db import connection, transaction, DatabaseError
from django.test import TransactionTestCase
from django.utils import timezone

from modules.accounts.services import register_adult

from modules.families.authorization import (
    family_authorization_transaction,
)

from modules.families.extraordinary_services import (
    revoke_guardian_extraordinarily,
    child_has_ordinary_communication_eligibility,
    _refresh_grace_locked,
)

from modules.families.models import (
    GuardianRelationship,
    GuardianReplacementGrace,
    GuardianGraceStatus,
    RelationshipStatus,
)

from modules.families.services import (
    create_family,
    create_child_in_family,
    create_guardian_invitation,
    accept_guardian_invitation,
)


class GuardianGraceTerminalGuardTests(TransactionTestCase):

    def setUp(self):

        self.primary = self.create_adult("primary")
        self.secondary = self.create_adult("secondary")

        self.family = create_family(
            creator=self.primary,
            name="Grace integrity QA",
        )

        self.child = create_child_in_family(
            family=self.family,
            actor=self.primary,
            alias="pgqagracechild",
            birth_date=(
                timezone.now().date()
                - timedelta(days=7 * 365)
            ),
            pin="482731",
        )

        secondary_rel = self.add_guardian(self.secondary)

        revoke_guardian_extraordinarily(
            operation_id=uuid.uuid4(),
            family_id=self.family.pk,
            child_id=self.child.pk,
            actor_id=self.primary.pk,
            target_relationship_id=secondary_rel.pk,
        )

        self.grace = GuardianReplacementGrace.objects.get(
            child=self.child
        )

        self.assertEqual(
            self.grace.status,
            GuardianGraceStatus.ACTIVE,
        )

    def create_adult(self, tag):

        return register_adult(
            email=f"pgqagrace{tag}@example.com",
            alias=f"pgqagrace{tag}",
            password="SyntheticTest-8472!x",
        )

    def add_guardian(self, adult):

        invitation = create_guardian_invitation(
            family=self.family,
            child=self.child,
            actor=self.primary,
            invitee_email=adult.email,
        )

        return accept_guardian_invitation(
            invitation=invitation,
            actor=adult,
        )

    def resolve_grace(self):

        replacement = self.create_adult("replacement")

        self.add_guardian(replacement)

        self.grace.refresh_from_db()

        self.assertEqual(
            self.grace.status,
            GuardianGraceStatus.RESOLVED,
        )

        self.assertIsNotNone(self.grace.resolved_at)

    def assert_terminal_protection(self, opposite_status):

        baseline = (
            GuardianReplacementGrace.objects
            .values()
            .get(pk=self.grace.pk)
        )

        operations = [
            (
                "status = %s, resolved_at = NULL",
                [GuardianGraceStatus.ACTIVE],
            ),
            (
                "status = %s",
                [opposite_status],
            ),
            (
                "resolved_at = resolved_at + interval '1 second'",
                [],
            ),
        ]

        for assignment, params in operations:

            with self.subTest(assignment=assignment):

                with self.assertRaises(DatabaseError) as error:

                    with transaction.atomic():

                        with connection.cursor() as cursor:

                            cursor.execute(
                                "UPDATE public."
                                "families_guardianreplacementgrace "
                                f"SET {assignment} WHERE id = %s",
                                [*params, self.grace.pk],
                            )

                cause = error.exception.__cause__

                state = (
                    getattr(cause, "sqlstate", None)
                    or getattr(cause, "pgcode", None)
                )

                self.assertEqual(state, "23514")

                self.assertIn(
                    "terminal state is immutable",
                    str(cause),
                )

                self.assertEqual(
                    GuardianReplacementGrace.objects
                    .values()
                    .get(pk=self.grace.pk),
                    baseline,
                )

    def test_resolved_state_is_immutable(self):

        self.resolve_grace()

        self.assert_terminal_protection(
            GuardianGraceStatus.EXPIRED
        )

    def test_expired_state_is_immutable(self):

        expires_at = self.grace.expires_at

        moments = [
            (
                expires_at - timedelta(microseconds=1),
                GuardianGraceStatus.ACTIVE,
                True,
            ),
            (
                expires_at,
                GuardianGraceStatus.EXPIRED,
                False,
            ),
            (
                expires_at + timedelta(seconds=1),
                GuardianGraceStatus.EXPIRED,
                False,
            ),
        ]

        for now, status, eligible in moments:

            with family_authorization_transaction():

                guardians = list(
                    GuardianRelationship.objects
                    .select_for_update()
                    .filter(
                        family=self.family,
                        child=self.child,
                        status=RelationshipStatus.ACTIVE,
                    )
                )

                self.assertEqual(len(guardians), 1)

                result = _refresh_grace_locked(
                    self.child.pk,
                    self.family.pk,
                    guardians,
                    now,
                )

                self.assertEqual(result.status, status)

                self.assertEqual(
                    child_has_ordinary_communication_eligibility(
                        family_id=self.family.pk,
                        child_id=self.child.pk,
                        now=now,
                    ),
                    eligible,
                )

        self.grace.refresh_from_db()

        self.assertEqual(
            self.grace.resolved_at,
            expires_at,
        )

        self.assert_terminal_protection(
            GuardianGraceStatus.RESOLVED
        )

    def test_terminal_noop_is_allowed(self):

        self.resolve_grace()

        baseline = (
            GuardianReplacementGrace.objects
            .values()
            .get(pk=self.grace.pk)
        )

        with connection.cursor() as cursor:

            cursor.execute(
                """
                UPDATE public.families_guardianreplacementgrace
                SET status = status,
                    resolved_at = resolved_at
                WHERE id = %s
                """,
                [self.grace.pk],
            )

            self.assertEqual(cursor.rowcount, 1)

        self.assertEqual(
            GuardianReplacementGrace.objects
            .values()
            .get(pk=self.grace.pk),
            baseline,
        )
