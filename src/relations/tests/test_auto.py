"""Franchises are made without anyone clicking."""

from unittest import mock

from django.test import TestCase

from catalog.models import ExternalId, Kind, Work
from relations import nesting, series, tasks
from relations.models import Franchise, FranchiseMembership, RelationCheck


class AutoTests(TestCase):
    """Title series and the draining job."""

    def test_base_title(self):
        """Numbers, roman numerals and subtitles are stripped."""
        self.assertEqual(series.base_title("The Witcher 3: Wild Hunt"), "witcher")
        self.assertEqual(series.base_title("Dark Souls III"), "dark souls")
        self.assertEqual(series.base_title("Doom"), "")

    def test_title_series_groups_same_kind_only(self):
        """Two games share a franchise; a film with the same words does not join."""
        for title in ("Dark Souls", "Dark Souls II", "Dark Souls III"):
            Work.objects.create(kind=Kind.GAME, title=title)
        Work.objects.create(kind=Kind.MOVIE, title="Dark Souls the Movie")
        Work.objects.create(kind=Kind.GAME, title="Elden Ring")
        self.assertEqual(series.apply_title_series(), 1)
        self.assertEqual(Franchise.objects.get().name, "Dark Souls")
        self.assertEqual(FranchiseMembership.objects.count(), 3)
        self.assertEqual(series.apply_title_series(), 0)

    def test_job_covers_every_work_once(self):
        """120 works are all asked, none twice, and a failure is retried."""
        for i in range(120):
            w = Work.objects.create(kind=Kind.MOVIE, title=f"Film {i}")
            ExternalId.objects.create(work=w, namespace="tmdb:movie", value=str(i))
        with (
            mock.patch(
                "relations.sources.fetch_tmdb_collection", return_value=None
            ) as get,
            mock.patch("relations.sources.apply_tmdb_collection"),
            mock.patch("relations.sources.fetch_wikidata_qid", return_value=None),
        ):
            tasks.refresh_relations()
            self.assertEqual(get.call_count, 120)
            tasks.refresh_relations()
            self.assertEqual(get.call_count, 120)
        self.assertEqual(RelationCheck.objects.count(), 240)  # two sources each

    def test_tmdb_work_finds_its_wikidata_franchise(self):
        """A work already in a TMDB series is still asked for its franchise."""
        w = Work.objects.create(kind=Kind.MOVIE, title="Ant-Man")
        ExternalId.objects.create(work=w, namespace="tmdb:movie", value="9")
        coll = Franchise.objects.create(name="Ant-Man", kind="series")
        FranchiseMembership.objects.create(franchise=coll, work=w)
        found = {"qid": "Q9", "label": "Marvel Cinematic Universe", "kind": "franchise"}
        with (
            mock.patch("relations.sources.fetch_tmdb_collection", return_value=None),
            mock.patch("relations.sources.fetch_wikidata_qid", return_value="Q1"),
            mock.patch("relations.sources.fetch_wikidata_series", return_value=found),
        ):
            tasks.refresh_relations()
        mcu = Franchise.objects.get(wikidata_qid="Q9")
        self.assertEqual(mcu.kind, "franchise")
        coll.refresh_from_db()
        self.assertEqual(coll.parent, mcu)

    def test_failed_lookup_is_retried(self):
        """A network error leaves the work unchecked."""
        w = Work.objects.create(kind=Kind.MOVIE, title="Film")
        ExternalId.objects.create(work=w, namespace="tmdb:movie", value="1")
        with (
            mock.patch("relations.sources.fetch_tmdb_collection", side_effect=OSError),
            mock.patch("relations.sources.fetch_wikidata_qid", side_effect=OSError),
            mock.patch("relations.tasks.BUDGET", 5),
        ):
            tasks.refresh_relations()
        self.assertEqual(RelationCheck.objects.count(), 0)

    def test_collection_is_a_series_nested_in_its_franchise(self):
        """An Ant-Man set is a series; the Wikidata franchise becomes its parent."""
        mcu = Franchise.objects.create(name="MCU", wikidata_qid="Q1")
        ant = Franchise.objects.create(name="Ant-Man", kind=Franchise.Kind.SERIES)
        for i in range(3):
            w = Work.objects.create(kind=Kind.MOVIE, title=f"Ant {i}")
            FranchiseMembership.objects.create(franchise=ant, work=w)
            FranchiseMembership.objects.create(franchise=mcu, work=w)
        self.assertEqual(nesting.nest_series(), 1)
        ant.refresh_from_db()
        self.assertEqual(ant.parent, mcu)
        self.assertEqual(series.apply_title_series(), 0)

    def test_pages_show_series_inside_franchise(self):
        """The list separates franchises from series; the page shows children."""
        from django.contrib.auth import get_user_model  # noqa: PLC0415

        user = get_user_model().objects.create_user("u", password="x")  # noqa: S106
        self.client.force_login(user)
        mcu = Franchise.objects.create(name="MCU", wikidata_qid="Q1")
        ant = Franchise.objects.create(
            name="Ant-Man", kind=Franchise.Kind.SERIES, parent=mcu
        )
        w = Work.objects.create(kind=Kind.MOVIE, title="Ant-Man")
        FranchiseMembership.objects.create(franchise=ant, work=w)
        page = self.client.get("/ml/franchises/").content.decode()
        self.assertIn("MCU", page)
        self.assertNotIn(">Ant-Man<", page.split("Series and sets")[0])
        detail = self.client.get(f"/ml/franchise/{mcu.id}/").content.decode()
        self.assertIn("Ant-Man", detail)
        self.assertIn("0 of 1 done", detail)
