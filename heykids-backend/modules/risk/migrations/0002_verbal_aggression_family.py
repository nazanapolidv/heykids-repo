from django.db import migrations, models


FAMILIES = [
    "VERBAL_AGGRESSION",
    "DIRECT_THREAT",
    "PERSONAL_INFORMATION",
    "SEXUAL_REQUEST",
    "CHILD_VULNERABILITY",
]

CHOICES = [
    ("VERBAL_AGGRESSION", "Verbal aggression"),
    ("DIRECT_THREAT", "Direct threat"),
    ("PERSONAL_INFORMATION", "Personal information"),
    ("SEXUAL_REQUEST", "Sexual request"),
    ("CHILD_VULNERABILITY", "Child vulnerability"),
]


class Migration(migrations.Migration):
    dependencies = [("risk", "0001_initial")]

    operations = [
        migrations.AlterField(
            model_name="riskassessment",
            name="correlation_family",
            field=models.CharField(choices=CHOICES, max_length=32),
        ),
        migrations.AlterField(
            model_name="riskevidence",
            name="correlation_family",
            field=models.CharField(choices=CHOICES, max_length=32),
        ),
        migrations.RemoveConstraint(
            model_name="riskassessment", name="risk_assess_family_valid",
        ),
        migrations.AddConstraint(
            model_name="riskassessment",
            constraint=models.CheckConstraint(
                condition=models.Q(correlation_family__in=FAMILIES),
                name="risk_assess_family_valid",
            ),
        ),
        migrations.RemoveConstraint(
            model_name="riskevidence", name="risk_ev_family_valid",
        ),
        migrations.AddConstraint(
            model_name="riskevidence",
            constraint=models.CheckConstraint(
                condition=models.Q(correlation_family__in=FAMILIES),
                name="risk_ev_family_valid",
            ),
        ),
    ]
