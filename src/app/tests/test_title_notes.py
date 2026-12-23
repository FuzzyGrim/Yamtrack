from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.template.loader import render_to_string
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from app import title_extras
from app.forms import get_update_form
from app.models import Item, Movie, Status, TitleNote, ViewPrefs
from catalog.models import Kind, Work
from gameplay.models import Run

METADATA = {"max_progress": 1}


@patch("app.providers.services.get_media_metadata", return_value=METADATA)
@patch("app.models.Item.fetch_releases")
class EntryAndTitleTests(TestCase):
    """Rough dates, pace and warnings, title language and the seasonal chart."""

    def setUp(self):
        """Create a user with one tracked movie."""
        self.user = get_user_model().objects.create_user(username="u", password="p")  # noqa: S106
        self.client.force_login(self.user)
        self.item = Item.objects.create(
            media_id="1",
            source="tmdb",
            media_type="movie",
            title="Sen to Chihiro",
            image="http://x/a.jpg",
            alt_titles={"en": "Spirited Away"},
        )

    def _movie(self):
        return Movie.objects.bulk_create(
            [Movie(user=self.user, item=self.item, status=Status.COMPLETED.value)]
        )[0]

    def test_about_a_year_and_unknown(self, *_mocks):
        """A year is kept as such, unknown clears the dates, a real date resets."""
        movie = self._movie()
        for changes, precision, year in (
            ({"about_year": 2023, "date_precision": "year"}, "year", 2023),
            ({"date_precision": "unknown"}, "unknown", None),
        ):
            form = get_update_form(movie, changes)
            self.assertTrue(form.is_valid(), form.errors)
            movie = form.save()
            self.assertEqual(movie.date_precision, precision)
            self.assertEqual(movie.end_date and movie.end_date.year, year)
        form = get_update_form(movie, {"end_date": "2024-02-03"})
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.save().date_precision, "")

    def test_start_and_end_are_exact_on_their_own(self, *_mocks):
        """An unknown start keeps an exact end; rough dates stay in order."""
        movie = self._movie()
        form = get_update_form(
            movie, {"start_precision": "unknown", "end_date": "2024-02-03"}
        )
        self.assertTrue(form.is_valid(), form.errors)
        movie = form.save()
        self.assertEqual((movie.start_precision, movie.date_precision), ("unknown", ""))
        self.assertIsNone(movie.start_date)
        self.assertEqual(movie.end_date.year, 2024)
        form = get_update_form(
            movie, {"start_precision": "year", "about_start_year": 2024}
        )
        self.assertTrue(form.is_valid(), form.errors)
        movie = form.save()
        self.assertEqual(movie.start_date, movie.end_date)
        self.assertEqual(movie.start_precision, "year")

    def test_pace_warnings_and_language(self, *_mocks):
        """Filter the list by pace; warnings and the other title are opt-in."""
        self._movie()
        url = reverse("medialist", args=["u", "movie"])
        self.client.post(
            reverse("ml_title_note"),
            {"item_id": self.item.pk, "pace": "slow", "warnings": "Flashing lights"},
        )
        self.assertEqual(TitleNote.objects.get().pace, "slow")
        page = self.client.get(url + "?pace=slow")
        self.assertContains(page, "Sen to Chihiro")
        self.assertNotContains(page, "Flashing lights")
        self.assertNotContains(self.client.get(url + "?pace=fast"), "Sen to Chihiro")
        self.client.post(
            reverse("ml_view_prefs"),
            {"title_language": "en", "content_warnings": "on"},
        )
        self.assertTrue(ViewPrefs.objects.get().content_warnings)
        page = self.client.get(url)
        self.assertContains(page, "Flashing lights")
        self.assertContains(page, "Spirited Away")
        self.user.refresh_from_db()
        block = render_to_string(
            "app/components/title_extras.html",
            title_extras.context(self.user, self.user, self.item),
        )
        self.assertIn(reverse("ml_title_note"), block)
        self.assertIn("Flashing lights", block)
        table = self.client.get(url + "?layout=table")
        self.assertContains(table, "Spirited Away")
        self.assertContains(table, "Slow")

    def test_seasonal_chart(self, *_mocks):
        """The chart lists a season with add buttons; a bad season is a 404."""
        row = {
            "media_id": "9",
            "source": "mal",
            "media_type": "anime",
            "title": "Frieren",
            "image": "http://x/b.jpg",
        }
        with patch("app.providers.mal.season", return_value=[row]) as fetch:
            page = self.client.get(reverse("seasonal", args=[2026, "fall"]))
        fetch.assert_called_once()
        self.assertContains(page, "Frieren")
        self.assertContains(page, "ml-act-track")
        self.assertContains(page, reverse("seasonal", args=[2027, "winter"]))
        bad = self.client.get(reverse("seasonal", args=[2026, "autumn"]))
        self.assertEqual(bad.status_code, 404)

    def test_play_day_grid(self, *_mocks):
        """A tapped day makes one run, dragging updates it and zero removes it."""
        work = Work.objects.create(kind=Kind.GAME, title="G")
        url = reverse("gp_day", args=[work.id])
        day = timezone.localdate()
        for hours in ("1", "2.5"):
            self.client.post(url, {"date": day, "hours": hours})
        self.assertEqual(float(Run.objects.get().hours), 2.5)
        later = self.client.post(url, {"date": day + timedelta(days=2), "hours": "1"})
        self.assertEqual(later.status_code, 400)
        self.client.post(url, {"date": day, "hours": "0"})
        self.assertFalse(Run.objects.exists())
