"""M4.5.16B — Gracia única y operación durable de revocación extraordinaria."""

import uuid
import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


IMMUTABLE_GRACE = """
CREATE FUNCTION families_guardian_grace_immutable_fn()
RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'DELETE' THEN
        RAISE EXCEPTION 'GuardianReplacementGrace history cannot be deleted'
          USING ERRCODE = '23514';
    END IF;
    IF (NEW.id, NEW.family_id, NEW.child_id, NEW.revoked_relationship_id,
        NEW.started_at, NEW.expires_at)
       IS DISTINCT FROM
       (OLD.id, OLD.family_id, OLD.child_id, OLD.revoked_relationship_id,
        OLD.started_at, OLD.expires_at) THEN
        RAISE EXCEPTION 'GuardianReplacementGrace grant is immutable'
          USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
END;
$$;
CREATE TRIGGER families_guardian_grace_immutable
BEFORE UPDATE OR DELETE ON families_guardianreplacementgrace
FOR EACH ROW EXECUTE FUNCTION families_guardian_grace_immutable_fn();
"""

DROP_IMMUTABLE_GRACE = """
DROP TRIGGER IF EXISTS families_guardian_grace_immutable
ON families_guardianreplacementgrace;
DROP FUNCTION IF EXISTS families_guardian_grace_immutable_fn();
"""


class Migration(migrations.Migration):
    dependencies = [
        ("families", "0001_initial"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="GuardianReplacementGrace",
            fields=[
                ("id", models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False, serialize=False)),
                ("started_at", models.DateTimeField()),
                ("expires_at", models.DateTimeField()),
                ("status", models.CharField(max_length=10, default="ACTIVE", choices=[
                    ("ACTIVE", "Vigente"), ("RESOLVED", "Resuelta"), ("EXPIRED", "Expirada"),
                ])),
                ("resolved_at", models.DateTimeField(null=True, blank=True)),
                ("family", models.ForeignKey(
                    on_delete=django.db.models.deletion.PROTECT,
                    to="families.family", related_name="guardian_replacement_graces",
                )),
                ("child", models.OneToOneField(
                    on_delete=django.db.models.deletion.PROTECT,
                    to=settings.AUTH_USER_MODEL, related_name="guardian_replacement_grace",
                )),
                ("revoked_relationship", models.ForeignKey(
                    on_delete=django.db.models.deletion.PROTECT,
                    to="families.guardianrelationship", related_name="replacement_graces_caused",
                )),
            ],
        ),
        migrations.AddConstraint(
            model_name="guardianreplacementgrace",
            constraint=models.CheckConstraint(
                condition=models.Q(expires_at__gt=models.F("started_at")),
                name="families_grace_positive_duration",
            ),
        ),
        migrations.AddConstraint(
            model_name="guardianreplacementgrace",
            constraint=models.CheckConstraint(
                condition=(
                    models.Q(status="ACTIVE", resolved_at__isnull=True)
                    | models.Q(status__in=["RESOLVED", "EXPIRED"], resolved_at__isnull=False)
                ),
                name="families_grace_status_resolution",
            ),
        ),
        migrations.CreateModel(
            name="FamilyExtraordinaryRevocation",
            fields=[
                ("id", models.UUIDField(primary_key=True, editable=False, serialize=False)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("family", models.ForeignKey(
                    on_delete=django.db.models.deletion.PROTECT,
                    to="families.family", related_name="extraordinary_revocations",
                )),
                ("child", models.ForeignKey(
                    on_delete=django.db.models.deletion.PROTECT,
                    to=settings.AUTH_USER_MODEL,
                    related_name="extraordinary_revocations_as_child",
                )),
                ("actor", models.ForeignKey(
                    on_delete=django.db.models.deletion.PROTECT,
                    to=settings.AUTH_USER_MODEL,
                    related_name="extraordinary_revocations_requested",
                )),
                ("revoked_relationship", models.ForeignKey(
                    on_delete=django.db.models.deletion.PROTECT,
                    to="families.guardianrelationship",
                    related_name="extraordinary_revocation_events",
                )),
                ("promoted_relationship", models.ForeignKey(
                    on_delete=django.db.models.deletion.PROTECT,
                    to="families.guardianrelationship", null=True, blank=True,
                    related_name="extraordinary_primary_promotions",
                )),
                ("grace", models.ForeignKey(
                    on_delete=django.db.models.deletion.PROTECT,
                    to="families.guardianreplacementgrace", null=True, blank=True,
                    related_name="extraordinary_revocations",
                )),
            ],
        ),
        migrations.RunSQL(
            "ALTER TABLE families_guardianreplacementgrace "
            "ADD CONSTRAINT families_grace_exact_seven_days "
            "CHECK (expires_at - started_at = INTERVAL '604800 seconds')",
            reverse_sql=(
                "ALTER TABLE families_guardianreplacementgrace "
                "DROP CONSTRAINT IF EXISTS families_grace_exact_seven_days"
            ),
        ),
        migrations.RunSQL(IMMUTABLE_GRACE, reverse_sql=DROP_IMMUTABLE_GRACE),
    ]
