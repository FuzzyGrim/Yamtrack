"""Hidden statuses, the wants page, guessed add-ons and the catch-up choices."""

from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from app.models import Item, MediaTypes, Movie, Sources, Status
from catalog.models import Kind, Work
from ledger import queues, tasks
from ledger.models import Progress
from relations.models import Franchise, FranchiseMembership, Relation
from social import wants


class ListPrefTests(TestCase):
    """The list settings change what list pages show."""

    def setUp(self):
        """One completed and one planned film."""
        self.user = get_user_model().objects.create_user(
            username="lists",
            password="pw12345678",  # noqa: S106
        )
        self.client.force_login(self.user)
        for n, status in ((1, Status.COMPLETED), (2, Status.PLANNING)):
            item = Item.objects.create(
                media_id=str(n),
                source=Sources.TMDB.value,
                media_type=MediaTypes.MOVIE.value,
                title=f"Film {n}",
                image="http://example.com/a.jpg",
            )
            Movie.objects.bulk_create(
                [Movie(item=item, user=self.user, status=status.value)]
            )

    def titles(self, **query):
        """Return the titles on the movie list."""
        url = reverse("medialist", args=[self.user.username, "movie"])
        page = self.client.get(url, query)
        return sorted(m.item.title for m in page.context["media_list"])

    def save(self, **data):
        """Post the list settings."""
        self.client.post(reverse("list_settings"), data)
        self.user.refresh_from_db()

    def test_default_shows_everything(self):
        """Without a choice nothing is hidden and the page renders."""
        self.assertEqual(self.titles(), ["Film 1", "Film 2"])
        self.assertContains(self.client.get(reverse("list_settings")), "hide_all")

    def test_hide_globally_and_per_type(self):
        """A global choice applies; a type's own choice replaces it."""
        self.save(hide_all=["Planning"])
        self.assertEqual(self.titles(), ["Film 1"])
        self.assertEqual(self.titles(status="Planning"), ["Film 1"])
        self.save(hide_all=["Planning"], own_movie="on")
        self.assertEqual(self.titles(status="All"), ["Film 1", "Film 2"])
        self.save(own_movie="on", hide_movie=["Completed"])
        self.assertEqual(self.titles(), ["Film 2"])

    def test_wants_in_menu_only_when_chosen(self):
        """The sidebar entry is off by default."""
        home = reverse("list_settings")
        labels = lambda page: [  # noqa: E731
            i["url"] for g in page.context["nav_groups"] for i in g["children"]
        ]
        self.assertNotIn(reverse("ml_wants"), labels(self.client.get(home)))
        self.save(show_wants_in_menu="on")
        self.assertIn(reverse("ml_wants"), labels(self.client.get(home)))

    def test_start_moves_a_planned_row(self):
        """Starting a want turns the leftover Planning row into In progress."""
        work = Work.objects.create(kind=Kind.MOVIE, title="Film 2")
        item = Item.objects.get(media_id="2")
        with patch.object(Work, "item", item, create=True):
            wants.start(self.user, work)
        self.assertEqual(Movie.objects.get(item=item).status, "In progress")

    def test_guessed_addon_setting(self):
        """A guess hides at once by default, or only once accepted."""
        item = Item.objects.create(
            media_id="g",
            source=Sources.IGDB.value,
            media_type=MediaTypes.GAME.value,
            title="Base Soundtrack",
            image="http://example.com/a.jpg",
        )
        base = Work.objects.create(kind=Kind.GAME, title="Base")
        addon = Work.objects.create(kind=Kind.GAME, title="Base Soundtrack", item=item)
        link = Relation.objects.create(
            from_work=addon,
            to_work=base,
            type=Relation.Type.ADDON,
            status=Relation.Status.SUGGESTED,
        )
        from app.views import _hide_linked  # noqa: PLC0415

        def shown():
            queryset = self.user.game_set.all()
            return _hide_linked(self.user, "game", queryset).count()

        from app.models import Game  # noqa: PLC0415

        Game.objects.bulk_create(
            [Game(item=item, user=self.user, status=Status.COMPLETED.value)]
        )
        self.assertEqual(shown(), 0)
        self.save()  # box unticked
        self.assertEqual(shown(), 1)
        self.assertContains(self.client.get(reverse("ml_review")), "is an add-on of")
        self.client.post(reverse("ml_decide", args=[link.pk]), {"verdict": "accepted"})
        self.assertEqual(shown(), 0)


class CatchUpPrefTests(TestCase):
    """Window, kinds, weekday and the switch are the user's."""

    def setUp(self):
        """Follow a franchise with a release in 40 days."""
        self.user = get_user_model().objects.create_user(
            username="catch",
            password="pw12345678",  # noqa: S106
        )
        self.client.force_login(self.user)
        self.today = timezone.localdate()
        old = Work.objects.create(kind=Kind.MOVIE, title="One")
        new = Work.objects.create(
            kind=Kind.MOVIE,
            title="Two",
            first_release_date=self.today + timedelta(days=40),
        )
        franchise = Franchise.objects.create(name="F")
        for work in (old, new):
            FranchiseMembership.objects.create(franchise=franchise, work=work)
        Progress.objects.create(user=self.user, work=old, status="Completed")

    def save(self, **data):
        """Post the catch-up form with defaults filled in."""
        form = {
            "catch_up_enabled": "on",
            "catch_up_weekday": "0",
            "catch_up_days_back": "14",
            "catch_up_days_ahead": "30",
            **data,
        }
        self.client.post(reverse("catch_up_settings"), form)
        self.user.refresh_from_db()

    def test_window_and_kinds(self):
        """A wider window finds it; another kind filters it out."""
        self.assertContains(self.client.get(reverse("notifications")), "catch_up_days")
        self.assertEqual(queues.catch_up(self.user), [])
        self.save(catch_up_days_ahead="60")
        self.assertEqual(len(queues.catch_up(self.user)), 1)
        self.save(catch_up_days_ahead="60", catch_up_kinds=["game"])
        self.assertEqual(queues.catch_up(self.user), [])

    def test_task_follows_weekday_and_switch(self):
        """Only users whose day is today and who keep it on are sent."""
        self.user.notification_urls = "json://localhost"
        self.user.save()
        today = self.today.weekday()

        def picked():
            with patch("ledger.insight.send_catch_up_digest") as send:
                tasks.catch_up_digest()
            return list(send.call_args.args[0])

        self.save(catch_up_weekday=str((today + 1) % 7))
        self.user.notification_urls = "json://localhost"
        self.user.save()
        self.assertEqual(picked(), [])
        self.save(catch_up_weekday=str(today))
        self.assertEqual(picked(), [self.user])
        self.save(catch_up_weekday=str(today), catch_up_enabled="")
        self.assertEqual(picked(), [])
