from django.conf import settings
from django.db import migrations

# The placeholder Yamtrack used to hotlink from TMDB. That URL now returns 403,
# so items saved with it show a broken image.
OLD_IMG_NONE = (
    "https://www.themoviedb.org/assets/2/v4/glyphicons/basic/"
    "glyphicons-basic-38-picture-grey-"
    "c2ebdbb057f2a7614185931650f8cee23fa137b93812ccb132b9df511df1cfac.svg"
)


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
