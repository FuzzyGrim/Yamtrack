"""Add the provider format of an item (anime: show, movie, OVA, special)."""

from django.db import migrations, models


class Migration(migrations.Migration):
    """Add Item.format."""

    dependencies = [("app", "0072_game_hidden")]

    operations = [
        migrations.AddField(
            model_name="item",
            name="format",
            field=models.CharField(blank=True, default="", max_length=30),
        ),
    ]
