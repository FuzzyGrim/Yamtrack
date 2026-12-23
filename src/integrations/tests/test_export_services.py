import csv
from io import StringIO
from xml.etree import ElementTree as ET

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from app.models import Anime, Item, MediaTypes, Movie, Sources, Status


class ExportServiceTests(TestCase):
    """Files for Letterboxd and MyAnimeList."""

    def setUp(self):
        """Track one movie and one anime."""
        self.user = get_user_model().objects.create_user("e", password="p")  # noqa: S106
        self.client.force_login(self.user)
        for model, kind, source in (
            (Movie, MediaTypes.MOVIE, Sources.TMDB),
            (Anime, MediaTypes.ANIME, Sources.MAL),
        ):
            item = Item.objects.create(
                media_id="1",
                source=source,
                media_type=kind,
                title=kind.value,
                image="https://image.url",
            )
            model.objects.bulk_create(
                [model(item=item, user=self.user, score=7, status=Status.COMPLETED)]
            )

    def get(self, service):
        """Download one export."""
        return self.client.get(reverse("export_service", args=[service]))

    def test_letterboxd(self):
        """A finished film becomes one diary row."""
        rows = list(csv.DictReader(StringIO(self.get("letterboxd").text)))
        self.assertEqual((rows[0]["tmdbID"], rows[0]["Rating10"]), ("1", "7"))

    def test_mal(self):
        """The anime list carries the MAL id and status."""
        node = ET.fromstring(self.get("mal-anime").content).find("anime")  # noqa: S314
        self.assertEqual(node.findtext("series_animedb_id"), "1")
        self.assertEqual(node.findtext("my_status"), "Completed")
        self.assertEqual(self.get("nope").status_code, 404)
