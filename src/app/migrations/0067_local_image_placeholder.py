from django.conf import settings
from django.db import migrations

from app.migrations._img_none import OLD_IMG_NONE


def use_local_placeholder(apps, schema_editor):
    """Point items saved with the TMDB placeholder at the local one."""
    Item = apps.get_model("app", "Item")
    Item.objects.filter(image=OLD_IMG_NONE).update(image=settings.IMG_NONE)


def use_tmdb_placeholder(apps, schema_editor):
    """Restore the TMDB placeholder URL."""
    Item = apps.get_model("app", "Item")
    Item.objects.filter(image=settings.IMG_NONE).update(image=OLD_IMG_NONE)


class Migration(migrations.Migration):

    dependencies = [
        ("app", "0066_add_anilist_source"),
    ]

    operations = [
        migrations.RunPython(use_local_placeholder, use_tmdb_placeholder),
    ]
