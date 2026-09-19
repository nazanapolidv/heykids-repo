from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ("audit", "0001_initial"),
    ]

    operations = [
        migrations.RunSQL(
            sql="""
                CREATE FUNCTION
                    audit_auditevent_append_only_guard_fn()
                RETURNS trigger
                LANGUAGE plpgsql
                AS $$
                BEGIN
                    RAISE EXCEPTION
                        'AuditEvent is append-only'
                        USING ERRCODE = '23514';

                    RETURN NULL;
                END;
                $$;
            """,
            reverse_sql="""
                DROP FUNCTION
                    audit_auditevent_append_only_guard_fn();
            """,
        ),
        migrations.RunSQL(
            sql="""
                CREATE TRIGGER
                    audit_auditevent_append_only_guard
                BEFORE UPDATE OR DELETE
                ON audit_auditevent
                FOR EACH ROW
                EXECUTE FUNCTION
                    audit_auditevent_append_only_guard_fn();
            """,
            reverse_sql="""
                DROP TRIGGER
                    audit_auditevent_append_only_guard
                ON audit_auditevent;
            """,
        ),
    ]
