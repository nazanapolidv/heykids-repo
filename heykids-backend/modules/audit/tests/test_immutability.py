import uuid

from django.db import DatabaseError, transaction
from django.test import TransactionTestCase

from modules.accounts.models import User
from modules.audit.models import AuditEvent
from modules.audit.services import record_audit_event


class AuditImmutabilityTests(TransactionTestCase):
    """
    Verifica la proteccion append-only de AuditEvent
    mediante PostgreSQL.
    """

    def setUp(self):
        self.actor = User.objects.create_adult(
            email="audit.immutable@example.com",
            alias="audit.immutable",
            password="TestPassword123!",
        )

        with transaction.atomic():
            self.event = record_audit_event(
                operation_id=uuid.uuid4(),
                actor_id=self.actor.pk,
                event_type="adult_contact.suspended",
                resource_type="adult_contact_relationship",
                resource_id=uuid.uuid4(),
                metadata={
                    "reason": "guardian_request",
                },
            )

    def test_aud_006_rejects_model_update(self):
        """
        AUD-006:
        No se permite modificar un evento existente
        mediante model.save().
        """

        self.event.event_type = "modified_event"

        with self.assertRaises(DatabaseError):
            with transaction.atomic():
                self.event.save()

        self.event.refresh_from_db()

        self.assertEqual(
            self.event.event_type,
            "adult_contact.suspended",
        )

    def test_aud_007_rejects_queryset_update(self):
        """
        AUD-007:
        No se permite modificar eventos mediante
        QuerySet.update().
        """

        with self.assertRaises(DatabaseError):
            with transaction.atomic():
                AuditEvent.objects.filter(
                    pk=self.event.pk,
                ).update(
                    event_type="modified_event",
                )

        self.event.refresh_from_db()

        self.assertEqual(
            self.event.event_type,
            "adult_contact.suspended",
        )

    def test_aud_008_rejects_queryset_delete(self):
        """
        AUD-008:
        No se permite eliminar eventos mediante
        QuerySet.delete().
        """

        with self.assertRaises(DatabaseError):
            with transaction.atomic():
                AuditEvent.objects.filter(
                    pk=self.event.pk,
                ).delete()

        self.assertTrue(
            AuditEvent.objects.filter(
                pk=self.event.pk,
            ).exists(),
        )

    def test_aud_009_rejects_direct_sql_update(self):
        """
        AUD-009:
        El trigger protege los eventos tambien
        frente a SQL ordinario que intenta
        modificar la tabla directamente.
        """

        with self.assertRaises(DatabaseError):
            with transaction.atomic():
                from django.db import connection

                with connection.cursor() as cursor:
                    cursor.execute(
                        """
                        UPDATE audit_auditevent
                        SET event_type = %s
                        WHERE id = %s
                        """,
                        [
                            "modified_event",
                            self.event.pk,
                        ],
                    )

        self.event.refresh_from_db()

        self.assertEqual(
            self.event.event_type,
            "adult_contact.suspended",
        )
