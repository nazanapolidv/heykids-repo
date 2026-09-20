# Generated for HeyKids M4.5.17B

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models
from django.db.models import F, Q


class Migration(migrations.Migration):

    dependencies = [
        ("messaging", "0001_initial"),
        ("contacts", "0006_adultcontactapproval_guardian_role_at_decision"),
        ("families", "0002_guardianreplacementgrace_familyextraordinaryrevocation"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AddField(
            model_name="conversation",
            name="conversation_type",
            field=models.CharField(
                choices=[
                    ("CHILD_CHILD", "Menor a menor"),
                    ("CHILD_ADULT", "Menor a adulto"),
                ],
                default="CHILD_CHILD",
                max_length=20,
            ),
        ),
        migrations.AddField(
            model_name="conversation",
            name="child",
            field=models.ForeignKey(
                blank=True, null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="messaging_child_conversations",
                to=settings.AUTH_USER_MODEL,
            ),
        ),
        migrations.AddField(
            model_name="conversation",
            name="adult",
            field=models.ForeignKey(
                blank=True, null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="messaging_adult_conversations",
                to=settings.AUTH_USER_MODEL,
            ),
        ),
        migrations.AlterField(
            model_name="conversation",
            name="pair",
            field=models.OneToOneField(
                blank=True, null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="conversation",
                to="contacts.contactpair",
            ),
        ),
        migrations.AddField(
            model_name="message",
            name="aad_version",
            field=models.PositiveSmallIntegerField(default=1),
        ),
        migrations.AddField(
            model_name="message",
            name="guardian_relationship",
            field=models.ForeignKey(
                blank=True, null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="messaging_messages",
                to="families.guardianrelationship",
            ),
        ),
        migrations.AddField(
            model_name="message",
            name="adult_contact_relationship",
            field=models.ForeignKey(
                blank=True, null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="messaging_messages",
                to="contacts.adultcontactrelationship",
            ),
        ),
        migrations.AlterField(
            model_name="message",
            name="authorization_relationship",
            field=models.ForeignKey(
                blank=True, null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="messaging_messages",
                to="contacts.contactrelationship",
            ),
        ),
        migrations.AddConstraint(
            model_name="conversation",
            constraint=models.CheckConstraint(
                condition=(
                    Q(
                        conversation_type="CHILD_CHILD",
                        pair__isnull=False,
                        child__isnull=True,
                        adult__isnull=True,
                    )
                    | Q(
                        conversation_type="CHILD_ADULT",
                        pair__isnull=True,
                        child__isnull=False,
                        adult__isnull=False,
                    )
                ),
                name="messaging_conv_participant_shape",
            ),
        ),
        migrations.AddConstraint(
            model_name="conversation",
            constraint=models.CheckConstraint(
                condition=(
                    Q(conversation_type="CHILD_CHILD")
                    | ~Q(child=F("adult"))
                ),
                name="messaging_conv_child_adult_distinct",
            ),
        ),
        migrations.AddConstraint(
            model_name="conversation",
            constraint=models.UniqueConstraint(
                fields=("child", "adult"),
                condition=Q(conversation_type="CHILD_ADULT"),
                name="messaging_conv_child_adult_unique",
            ),
        ),
        migrations.AddIndex(
            model_name="conversation",
            index=models.Index(
                fields=["conversation_type", "child"],
                name="messaging_conv_type_child_idx",
            ),
        ),
        migrations.AddIndex(
            model_name="conversation",
            index=models.Index(
                fields=["conversation_type", "adult"],
                name="messaging_conv_type_adult_idx",
            ),
        ),
        migrations.AddConstraint(
            model_name="message",
            constraint=models.CheckConstraint(
                condition=(
                    Q(
                        aad_version=1,
                        authorization_relationship__isnull=False,
                        guardian_relationship__isnull=True,
                        adult_contact_relationship__isnull=True,
                    )
                    | Q(
                        aad_version=2,
                        authorization_relationship__isnull=True,
                        guardian_relationship__isnull=False,
                        adult_contact_relationship__isnull=True,
                    )
                    | Q(
                        aad_version=3,
                        authorization_relationship__isnull=True,
                        guardian_relationship__isnull=True,
                        adult_contact_relationship__isnull=False,
                    )
                ),
                name="messaging_msg_aad_auth_consistent",
            ),
        ),
    ]
