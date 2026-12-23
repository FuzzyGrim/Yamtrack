from unittest import mock

from django.test import TestCase

from app.models import Item, MediaTypes
from catalog import backfill
from catalog.models import ComicDetail


class OriginTests(TestCase):
    """A manhwa leaves the Manga shelf without a MAL import."""

    @mock.patch("catalog.backfill.services.get_media_metadata")
    def test_origin_comes_from_mal_and_is_kept(self, metadata):
        """MAL's type fills an empty origin and never replaces one."""
        metadata.return_value = {"details": {"format": "Manhwa"}}
        item = Item.objects.create(
            media_id="121496",
            source="mal",
            media_type=MediaTypes.MANGA.value,
            title="Solo Leveling",
        )
        backfill.run()
        self.assertEqual(ComicDetail.objects.get(work__item=item).origin, "manhwa")
        self.assertEqual(backfill.set_origins(), 0)
