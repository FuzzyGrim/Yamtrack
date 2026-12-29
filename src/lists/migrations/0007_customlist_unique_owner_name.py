"""Add the unique constraint on the name of the lists of each owner.

Kept separate from 0006: on PostgreSQL, adding a constraint in the same transaction
as the RunPython renames can fail with "pending trigger events".
"""

from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    """Require unique list names for each owner."""

    dependencies = [
        ("lists", "0006_rename_duplicate_lists"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AddConstraint(
            model_name="customlist",
            constraint=models.UniqueConstraint(
                fields=("owner", "name"),
                name="lists_customlist_unique_owner_name",
            ),
        ),
    ]
