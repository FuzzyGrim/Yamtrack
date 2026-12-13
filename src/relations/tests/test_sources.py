from django.test import TestCase

from catalog.models import ExternalId, Kind, Work
from relations import sources
from relations.models import Franchise, FranchiseMembership, Relation


def _movie(title, tmdb_id):
    work = Work.objects.create(kind=Kind.MOVIE, title=title)
    ExternalId.objects.create(work=work, namespace="tmdb:movie", value=str(tmdb_id))
    return work


class SourcesTests(TestCase):
    """Automatic relation sources."""

    def test_tmdb_collection_orders_by_release_and_is_idempotent(self):
        """Parts in the catalog join one franchise with sequel/prequel edges."""
        a, b, c = _movie("A", 1), _movie("B", 2), _movie("C", 3)
        collection = {
            "name": "Trilogy",
            "parts": [
                {"id": 3, "release_date": "2005-01-01"},
                {"id": 1, "release_date": "2001-01-01"},
                {"id": 2, "release_date": "2003-01-01"},
                {"id": 99, "release_date": "2007-01-01"},  # not in catalog
            ],
        }
        sources.apply_tmdb_collection(collection)
        sources.apply_tmdb_collection(collection)
        self.assertEqual(Franchise.objects.count(), 1)
        self.assertEqual(FranchiseMembership.objects.count(), 3)
        self.assertTrue(
            Relation.objects.filter(from_work=b, to_work=a, type="prequel").exists()
        )
        self.assertTrue(
            Relation.objects.filter(from_work=b, to_work=c, type="sequel").exists()
        )
        self.assertEqual(Relation.objects.count(), 4)

    def test_single_part_collection_is_ignored(self):
        """A collection with fewer than two known works makes nothing."""
        _movie("A", 1)
        collection = {
            "name": "Solo",
            "parts": [{"id": 1, "release_date": "2001-01-01"}],
        }
        self.assertIsNone(sources.apply_tmdb_collection(collection))
        self.assertEqual(Franchise.objects.count(), 0)

    def test_wikidata_series_membership(self):
        """A work joins the Wikidata franchise node, once."""
        work = _movie("A", 1)
        series = {"qid": "Q673", "label": "One Piece"}
        sources.apply_wikidata_series(work, series)
        sources.apply_wikidata_series(work, series)
        self.assertEqual(Franchise.objects.get().wikidata_qid, "Q673")
        self.assertEqual(FranchiseMembership.objects.count(), 1)
        self.assertIsNone(sources.apply_wikidata_series(work, None))

    def test_manual_link_is_idempotent(self):
        """Linking twice keeps one edge."""
        a, b = _movie("A", 1), _movie("B", 2)
        sources.link(a, b, "adaptation")
        sources.link(a, b, "adaptation")
        self.assertEqual(Relation.objects.count(), 1)
