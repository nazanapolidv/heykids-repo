# M4.5: registrar el rol al momento de cada decision administrativa.
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("contacts", "0005_adultcontactrequest_family"),
    ]

    operations = [
        migrations.AddField(
            model_name="adultcontactapproval",
            name="guardian_role_at_decision",
            field=models.CharField(
                max_length=10,
                choices=[("PRIMARY", "Principal"), ("SECONDARY", "Secundario")],
                null=True,
                blank=True,
            ),
        ),
    ]
