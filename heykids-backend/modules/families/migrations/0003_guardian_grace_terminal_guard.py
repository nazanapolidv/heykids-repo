"""
PGQA-INC-002.

Protect terminal GuardianReplacementGrace states
against direct database modifications.
"""

from django.db import migrations


FORWARD_SQL = """
CREATE OR REPLACE FUNCTION
    public.families_guardian_grace_immutable_fn()
RETURNS trigger
LANGUAGE plpgsql
SECURITY INVOKER
SET search_path = pg_catalog
AS $function$
BEGIN
    -- Original: prohibit deletion of historical grants.
    IF TG_OP = 'DELETE' THEN
        RAISE EXCEPTION
            'GuardianReplacementGrace history cannot be deleted'
            USING ERRCODE = '23514';
    END IF;

    -- Original: protect immutable grant attributes.
    IF (
        NEW.id,
        NEW.family_id,
        NEW.child_id,
        NEW.revoked_relationship_id,
        NEW.started_at,
        NEW.expires_at
    ) IS DISTINCT FROM (
        OLD.id,
        OLD.family_id,
        OLD.child_id,
        OLD.revoked_relationship_id,
        OLD.started_at,
        OLD.expires_at
    ) THEN
        RAISE EXCEPTION
            'GuardianReplacementGrace grant is immutable'
            USING ERRCODE = '23514';
    END IF;

    -- INC-002: terminal states are irreversible.
    IF OLD.status IN ('RESOLVED', 'EXPIRED')
       AND (
           NEW.status,
           NEW.resolved_at
       ) IS DISTINCT FROM (
           OLD.status,
           OLD.resolved_at
       ) THEN
        RAISE EXCEPTION
            'GuardianReplacementGrace terminal state is immutable'
            USING ERRCODE = '23514';
    END IF;

    RETURN NEW;
END;
$function$;
"""


REVERSE_SQL = """
CREATE OR REPLACE FUNCTION public.families_guardian_grace_immutable_fn()
 RETURNS trigger
 LANGUAGE plpgsql
AS $function$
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
$function$
;
"""


class Migration(migrations.Migration):

    dependencies = [
        (
            "families",
            "0002_guardianreplacementgrace_familyextraordinaryrevocation",
        ),
    ]

    operations = [
        migrations.RunSQL(
            sql=FORWARD_SQL,
            reverse_sql=REVERSE_SQL,
        ),
    ]
