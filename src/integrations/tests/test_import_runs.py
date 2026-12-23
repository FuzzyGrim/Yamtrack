from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from app.mixins import disable_fetch_releases
from app.models import Item, MediaTypes, Movie, Sources, Status
from integrations import importrun
from integrations.models import ImportRun
from integrations.tasks import import_media


def make_item(media_id, title):
    """Make item."""
    return Item.objects.create(
        media_id=media_id,
        source=Sources.TMDB.value,
        media_type=MediaTypes.MOVIE.value,
        title=title,
        image="x",
    )


@patch("integrations.tasks.events.tasks.reload_calendar.delay")
class ImportRunTests(TestCase):
    """Importruntests."""

    def setUp(self):
        """Create the fixtures."""
        self.user = get_user_model().objects.create_user(
            username="runner",
            password="pw",  # noqa: S106
        )
        with disable_fetch_releases():
            self.old = Movie.objects.create(
                user=self.user,
                item=make_item("1", "Old"),
                status=Status.PLANNING.value,
            )

    def importer(self, _identifier, user, _mode):
        """Add one movie and change another."""
        Movie.objects.bulk_create(
            [
                Movie(
                    user=user,
                    item=make_item("2", "New"),
                    status=Status.PLANNING.value,
                )
            ]
        )
        Movie.objects.filter(pk=self.old.pk).update(score=8)
        return {"movie": 1}, "Couldn't find a match in TMDB for title: Lost Film"

    def test_preview_saves_nothing(self, reload):
        """Preview saves nothing."""
        message = import_media(self.importer, "", self.user.id, "new:preview")

        self.assertIn("Preview", message)
        self.assertEqual(Movie.objects.count(), 1)
        self.assertIsNone(Movie.objects.get().score)
        run = ImportRun.objects.get()
        self.assertTrue(run.dry_run)
        self.assertEqual([e[2] for e in run.created], ["New"])
        reload.assert_not_called()

    def test_report_and_undo(self, _reload):
        """Report and undo."""
        import_media(self.importer, "", self.user.id, "new")
        run = ImportRun.objects.get()
        self.client.force_login(self.user)

        page = self.client.get(reverse("import_report", args=[run.pk]))
        self.assertContains(page, "Lost Film")
        self.assertContains(page, "New")
        self.assertEqual(importrun.lines(run)[1][0][1], "Lost Film")

        self.client.post(reverse("import_undo", args=[run.pk]))
        self.assertEqual(
            list(Movie.objects.values_list("pk", flat=True)), [self.old.pk]
        )
        self.assertIsNone(Movie.objects.get().score)

    def test_undo_brings_back_removed_entries(self, _reload):
        """Undo brings back entries an overwrite removed."""

        def overwrite(_identifier, _user, _mode):
            Movie.objects.all().delete()
            return {}, None

        import_media(overwrite, "", self.user.id, "overwrite")
        self.assertFalse(Movie.objects.exists())

        with disable_fetch_releases():
            importrun.undo(ImportRun.objects.get())

        self.assertEqual(Movie.objects.get().pk, self.old.pk)

    def test_undo_keeps_later_edits(self, _reload):
        """Undo keeps later edits."""
        import_media(self.importer, "", self.user.id, "new")
        Movie.objects.filter(pk=self.old.pk).update(score=3)

        kept = importrun.undo(ImportRun.objects.get())

        self.assertEqual(kept, 1)
        self.assertEqual(Movie.objects.get(pk=self.old.pk).score, 3)

    def test_triage_rates_and_dates(self, _reload):
        """Triage rates and dates."""
        Movie.objects.filter(pk=self.old.pk).update(status=Status.IN_PROGRESS.value)
        self.client.force_login(self.user)
        url = reverse("import_triage")
        self.assertContains(self.client.get(url), "Old")

        with disable_fetch_releases():
            self.client.post(
                url,
                {
                    "model": "movie",
                    "pk": self.old.pk,
                    "score": "7",
                    "date": "2025-03-01",
                },
            )

        movie = Movie.objects.get(pk=self.old.pk)
        self.assertEqual(movie.score, 7)
        self.assertEqual(movie.end_date.date().isoformat(), "2025-03-01")

    def test_others_cannot_see_a_report(self, _reload):
        """Others cannot see a report."""
        run = ImportRun.objects.create(user=self.user, source="imdb", mode="new")
        other = get_user_model().objects.create_user(
            username="other",
            password="pw",  # noqa: S106
        )
        self.client.force_login(other)

        response = self.client.get(reverse("import_report", args=[run.pk]))

        self.assertEqual(response.status_code, 404)

    def test_import_page_has_preview_box(self, _reload):
        """Import page has preview box."""
        self.client.force_login(self.user)
        page = self.client.get(reverse("import_data"))
        self.assertContains(page, 'name="preview"')
