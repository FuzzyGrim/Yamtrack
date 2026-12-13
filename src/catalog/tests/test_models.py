from django.db import IntegrityError, transaction
from django.test import TestCase

from app.models import Item, MediaTypes, Sources
from catalog import backfill, claims
from catalog.models import Edition, ExternalId, Kind, Part, Work


class CatalogTests(TestCase):
    """Catalog invariants."""

    def test_external_id_unique(self):
        """The same (namespace, value) cannot point at two works."""
        a = Work.objects.create(kind=Kind.MOVIE, title="A")
        b = Work.objects.create(kind=Kind.MOVIE, title="B")
        ExternalId.objects.create(work=a, namespace="tmdb:movie", value="1")
        with self.assertRaises(IntegrityError), transaction.atomic():
            ExternalId.objects.create(work=b, namespace="tmdb:movie", value="1")
        ExternalId.objects.create(work=b, namespace="tmdb:tv", value="1")

    def test_locked_claim_survives_refresh(self):
        """A provider refresh never overwrites a user-locked value."""
        work = Work.objects.create(kind=Kind.MOVIE, title="A")
        claims.record_provider_value(work, "title", "Provider", "tmdb")
        claims.set_user_value(work, "title", "Mine")
        claims.record_provider_value(work, "title", "Provider 2", "tmdb")
        self.assertEqual(claims.resolve(work, "title", ["tmdb"]), "Mine")

    def test_priority_picks_best_source(self):
        """Without a lock the per-kind provider priority decides."""
        work = Work.objects.create(kind=Kind.MOVIE, title="A")
        claims.record_provider_value(work, "overview", "x", "tvdb")
        claims.record_provider_value(work, "overview", "y", "tmdb")
        self.assertEqual(claims.resolve(work, "overview", ["tmdb", "tvdb"]), "y")

    def test_backfill_is_idempotent(self):
        """Backfilling twice creates no new rows, and maps seasons and episodes."""
        tv = Item.objects.create(
            media_id="1", source=Sources.TMDB, media_type=MediaTypes.TV, title="Show"
        )
        Item.objects.create(
            media_id="1",
            source=Sources.TMDB,
            media_type=MediaTypes.SEASON,
            title="Show",
            season_number=1,
        )
        Item.objects.create(
            media_id="1",
            source=Sources.TMDB,
            media_type=MediaTypes.EPISODE,
            title="Show",
            season_number=1,
            episode_number=2,
        )
        Item.objects.create(
            media_id="9", source=Sources.MAL, media_type=MediaTypes.ANIME, title="A"
        )
        first = backfill.run()
        second = backfill.run()
        self.assertEqual(first, {"work": 2, "edition": 1, "part": 1})
        self.assertEqual(second, {"work": 0, "edition": 0, "part": 0})
        work = Work.objects.get(item=tv)
        self.assertEqual(work.kind, Kind.SHOW)
        self.assertEqual(Edition.objects.get().work, work)
        self.assertEqual(Part.objects.get().edition.number, 1)
        self.assertEqual(Work.objects.get(title="A").facets, ["anime"])
        self.assertTrue(ExternalId.objects.filter(namespace="mal:anime").exists())
