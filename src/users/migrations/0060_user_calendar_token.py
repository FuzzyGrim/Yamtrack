from django.db import migrations, models
from django.db.models import F

import users.models


def copy_token(apps, _schema_editor):
    """Use the current token for the calendar so existing links keep working."""
    User = apps.get_model("users", "User")
    User.objects.update(calendar_token=F("token"))


class Migration(migrations.Migration):
    """Give the calendar link its own token."""

    dependencies = [
        ("users", "0059_update_italian_language_code"),
    ]

    operations = [
        migrations.AddField(
            model_name="user",
            name="calendar_token",
            field=models.CharField(max_length=32, null=True),
        ),
        migrations.RunPython(copy_token, migrations.RunPython.noop),
        migrations.AlterField(
            model_name="user",
            name="calendar_token",
            field=models.CharField(
                default=users.models.generate_token,
                help_text="Read-only token for the calendar link",
                max_length=32,
                unique=True,
            ),
        ),
    ]
