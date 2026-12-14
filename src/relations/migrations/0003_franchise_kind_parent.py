"""Franchise gets a kind and a parent so series can nest inside franchises."""

import django.db.models.deletion
from django.db import migrations, models


def split_kinds(apps, schema_editor):
    """Wikidata-rooted nodes stay franchises; harvested collections become series."""
    franchise = apps.get_model("relations", "Franchise")
    franchise.objects.filter(wikidata_qid="").update(kind="series")


class Migration(migrations.Migration):
    """Add kind and parent."""

    dependencies = [("relations", "0002_relationcheck")]

    operations = [
        migrations.AddField(
            model_name="franchise",
            name="kind",
            field=models.CharField(
                choices=[("franchise", "Franchise"), ("series", "Series")],
                default="franchise",
                max_length=10,
            ),
        ),
        migrations.AddField(
            model_name="franchise",
            name="parent",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="children",
                to="relations.franchise",
            ),
        ),
        migrations.RunPython(split_kinds, migrations.RunPython.noop),
    ]
