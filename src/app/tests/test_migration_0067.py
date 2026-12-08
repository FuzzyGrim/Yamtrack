import importlib

from django.apps import apps
from django.conf import settings
from django.contrib.staticfiles import finders
from django.test import SimpleTestCase, TestCase

from app.models import Item, MediaTypes, Sources

migration_module = importlib.import_module(
    "app.migrations.0067_local_image_placeholder",
)


class ImagePlaceholderTests(SimpleTestCase):
    """The placeholder image is served by Yamtrack itself."""

    def test_placeholder_is_a_local_static_file(self):
        """IMG_NONE is a path under STATIC_URL whose file is shipped."""
        self.assertTrue(settings.IMG_NONE.startswith("/static/"))
        relative_path = settings.IMG_NONE.removeprefix("/static/")
        self.assertIsNotNone(finders.find(relative_path))


class LocalImagePlaceholderMigrationTests(TestCase):
    """Data migration 0067 replaces the TMDB placeholder in stored items."""

    def _create_item(self, media_id, image):
        return Item.objects.create(
            media_id=media_id,
            source=Sources.TMDB.value,
            media_type=MediaTypes.MOVIE.value,
            title="Movie",
            image=image,
        )

    def test_tmdb_placeholder_is_replaced(self):
        """An item saved with the TMDB placeholder gets the local one."""
        item = self._create_item("1", migration_module.OLD_IMG_NONE)

        migration_module.use_local_placeholder(apps, None)

        item.refresh_from_db()
        self.assertEqual(item.image, settings.IMG_NONE)

    def test_real_image_is_kept(self):
        """An item with real artwork is left untouched."""
        item = self._create_item("2", "https://image.tmdb.org/t/p/w500/poster.jpg")

        migration_module.use_local_placeholder(apps, None)

        item.refresh_from_db()
        self.assertEqual(item.image, "https://image.tmdb.org/t/p/w500/poster.jpg")

    def test_reverse_restores_tmdb_placeholder(self):
        """Reversing the migration restores the TMDB placeholder."""
        item = self._create_item("3", settings.IMG_NONE)

        migration_module.use_tmdb_placeholder(apps, None)

        item.refresh_from_db()
        self.assertEqual(item.image, migration_module.OLD_IMG_NONE)
