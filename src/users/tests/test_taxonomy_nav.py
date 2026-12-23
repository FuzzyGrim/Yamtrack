from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from app import config
from app.forms import get_update_form
from app.models import Comic, Item, Manga, Movie, Status
from catalog.backfill import work_for_item
from catalog.models import ComicDetail, Kind, Work
from integrations.imports.mal import MyAnimeListImporter
from ledger import navigation
from ledger.models import Experience
from sports.models import Event, Follow


def _track(user, model, media_type, title, **extra):
    item = Item.objects.create(
        media_id=title,
        source="manual",
        media_type=media_type,
        title=title,
        image="https://example.com/a.jpg",
    )
    model.objects.bulk_create(
        [model(item=item, user=user, status=Status.COMPLETED.value, **extra)]
    )
    return item


class TaxonomyNavTests(TestCase):
    """Sidebar tree, its settings, the shelves it links to and offered statuses."""

    def setUp(self):
        """Log a user in."""
        self.user = get_user_model().objects.create_user(
            username="n", nav_prefs={"_empty": "show"}
        )
        self.client.force_login(self.user)

    def _nodes(self):
        tree = navigation.tree(self.user, self.user.get_enabled_media_types())
        return {node["key"]: node for node, _depth in navigation.flat(tree)}

    def test_every_link_answers_and_nests_three_levels(self):
        """Every sidebar entry opens, and the tree never goes deeper than three."""
        Follow.objects.create(
            user=self.user, kind="team", name="Ferencvaros", sport="Soccer"
        )
        nodes = self._nodes()
        for key in (
            "visual/manhwa",
            "reading/fanfic",
            "listen/podcasts",
            "listen/audiobooks",
            "sports/sport/soccer",
            "events/theatre",
            "collection/tools/ml_bulk",
        ):
            self.assertIn(key, nodes)
        tree = navigation.tree(self.user, self.user.get_enabled_media_types())
        self.assertEqual(max(depth for _n, depth in navigation.flat(tree)), 2)
        for node in nodes.values():
            if node["url"]:
                self.assertEqual(
                    self.client.get(node["url"]).status_code, 200, node["url"]
                )

    def test_every_library_offers_an_add_button(self):
        """The "+" searches the library's own type."""
        page = self.client.get(reverse("medialist", args=[self.user.username, "book"]))
        self.assertContains(page, 'name="media_type" value="book"')
        self.assertContains(page, "?media_type=book")

    def test_shelves_show_what_their_link_promises(self):
        """A manhwa of either type and an unsorted book are listed, not lost."""
        manhwa = _track(self.user, Manga, "manga", "Tower")
        ComicDetail.objects.create(work=work_for_item(manhwa), origin="manhwa")
        _track(self.user, Manga, "manga", "Berserk")
        _track(self.user, Comic, "comic", "Saga")
        for shelf, title in (
            ("manhwa", "Tower"),
            ("manga", "Berserk"),
            ("comics", "Saga"),
        ):
            page = self.client.get(reverse("ml_visual", args=[shelf]) + "?sort=score")
            self.assertEqual([m.item.title for m in page.context["rows"]], [title])
        url = reverse("medialist", args=["n", "manga"])
        page = self.client.get(f"{url}?origin=manga")
        titles = [m.item.title for m in page.context["media_list"]]
        self.assertEqual(titles, ["Berserk"])

    def test_sort_by_release_and_added(self):
        """Release date puts the newer first, undated last."""
        old = _track(self.user, Movie, "movie", "Old")
        new = _track(self.user, Movie, "movie", "New")
        _track(self.user, Movie, "movie", "Unknown")
        for item, date in ((old, "1990-01-01"), (new, "2020-01-01")):
            work = work_for_item(item)
            work.first_release_date = date
            work.save()
        url = reverse("medialist", args=["n", "movie"])
        page = self.client.get(f"{url}?sort=release_date")
        titles = [m.item.title for m in page.context["media_list"]]
        self.assertEqual(titles, ["New", "Old", "Unknown"])
        self.assertEqual(self.client.get(f"{url}?sort=date_added").status_code, 200)

    def test_settings_hide_rename_reorder(self):
        """The settings page changes the built sidebar and can reset it."""
        url = reverse("nav_settings")
        self.assertContains(self.client.get(url), "label_visual/manhwa")
        post = {f"show_{key}": "on" for key in self._nodes() if key != "events"}
        post["label_watch"] = "Screen"
        post["order_social"] = "1"
        self.client.post(url, post)
        self.user.refresh_from_db()
        groups = navigation.build(self.user, "/", self.user.get_enabled_media_types())
        self.assertEqual(groups[0]["key"], "social")
        self.assertIn("Screen", [g["label"] for g in groups])
        self.assertNotIn("events", [g["key"] for g in groups])
        self.client.post(url, {"reset": "1"})
        self.user.refresh_from_db()
        self.assertEqual(self.user.nav_prefs, {})

    def test_offered_statuses_keep_the_one_in_use(self):
        """A chosen set replaces the default but never hides a status in use."""
        _track(self.user, Movie, "movie", "Seen")
        self.client.post(reverse("list_settings"), {"offer_movie": ["Planning"]})
        self.user.refresh_from_db()
        offered = [value for value, _label in config.statuses_for("movie", self.user)]
        self.assertEqual(offered, ["Completed", "Planning"])

    def test_podcast_add_list_log(self):
        """A podcast can be added, listed and logged."""
        url = reverse("ml_podcasts")
        self.client.post(url, {"title": "Radiolab"})
        work = Work.objects.get(kind=Kind.PODCAST)
        self.client.post(reverse("ml_log", args=[work.id]))
        self.assertEqual(Experience.objects.filter(work=work).count(), 1)
        self.assertContains(self.client.get(url), "logged 1")

    def test_sport_filter(self):
        """A sport entry lists its events, also those a follow places there."""
        Follow.objects.create(
            user=self.user, kind="competition", name="NB I", sport="Soccer"
        )
        now = timezone.now()
        Event.objects.create(title="Derby", competition="NB I", starts_at=now)
        Event.objects.create(title="Grand Prix", sport="Motorsport", starts_at=now)
        page = self.client.get(reverse("ml_events") + "?sport=Soccer")
        self.assertEqual([e.title for e, _status in page.context["rows"]], ["Derby"])

    def test_mal_origin_never_overrides(self):
        """A MAL import fills an empty origin and keeps a hand-set one."""
        ids = {}
        for title, origin in (("a", ""), ("b", "western")):
            item = _track(self.user, Manga, "manga", title)
            Item.objects.filter(pk=item.pk).update(source="mal")
            item.refresh_from_db()
            work = work_for_item(item)
            ComicDetail.objects.create(work=work, origin=origin)
            ids[title] = work.id
        importer = MyAnimeListImporter("x", self.user, "new")
        importer.origins = {"a": "manhwa", "b": "manhwa"}
        importer._set_origins()
        got = dict(ComicDetail.objects.values_list("work_id", "origin"))
        self.assertEqual(got, {ids["a"]: "manhwa", ids["b"]: "western"})

    def test_one_active_entry_and_no_empty_headings(self):
        """A filtered page lights only its entry; an emptied heading goes away."""
        groups = navigation.build(
            self.user,
            reverse("ml_events"),
            self.user.get_enabled_media_types(),
            {"type": "match"},
        )
        nodes = [node for node, _depth in navigation.flat(groups)]
        self.assertEqual(
            [n["key"] for n in nodes if n["active"]],
            ["sports/match"],
        )
        self.user.nav_prefs = {
            f"collection/library/{route}": {"hidden": True}
            for route in ("ml_franchises", "lists", "ml_creators")
        }
        groups = navigation.build(self.user, "/", self.user.get_enabled_media_types())
        keys = [node["key"] for node, _depth in navigation.flat(groups)]
        self.assertNotIn("collection/library", keys)

    def test_narrowed_statuses_still_accept_a_default_one(self):
        """The menu narrows, but saving a default status keeps working."""
        self.user.offered_statuses = {"movie": ["Planning"]}
        self.user.save()
        item = _track(self.user, Movie, "movie", "Seen")
        media = Movie.objects.get(item=item)
        form = get_update_form(media, {"status": Status.DROPPED.value})
        self.assertNotIn("status", form.errors)

    def test_browse_origin_keeps_unsorted_manga(self):
        """Manga with no origin set is still browsed as manga."""
        work = work_for_item(_track(self.user, Manga, "manga", "Berserk"))
        page = self.client.get(reverse("ml_browse") + "?kind=comic&origin=manga")
        self.assertIn(work, page.context["works"])
