from datetime import date, datetime
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from ledger.models import SavedView
from listens import navidrome_sync
from listens.ingest import record
from listens.models import Take, Track


def fake_navidrome(path, **params):
    """Fake navidrome."""
    if path == "getStarred2":
        return {"starred2": {"song": [{"artist": "A", "title": "One"}]}}
    if path == "search3" and params["query"] == "Two":
        return {
            "searchResult3": {"song": [{"id": "s2", "artist": "A", "title": "Two"}]}
        }
    return {}


@override_settings(LASTFM_SESSION_KEY="", LISTENBRAINZ_TOKEN="")
class LovedAndPlaylistTests(TestCase):
    """Lovedandplaylisttests."""

    def setUp(self):
        """Create the fixtures."""
        self.user = get_user_model().objects.create_user(
            username="listener",
            password="pw",  # noqa: S106
        )
        when = timezone.make_aware(datetime(2026, 3, 2, 12))  # noqa: DTZ001
        for ref, title in (("1", "One"), ("2", "Two")):
            record(self.user, "manual", ref, when, "A", title)

    @patch("listens.navidrome_sync._call", side_effect=fake_navidrome)
    def test_loved_goes_both_ways(self, call):
        """Loved goes both ways."""
        two = Track.objects.get(title="Two")
        Take.objects.create(user=self.user, track=two, loved=True)

        self.assertEqual(navidrome_sync.pull_loved(self.user), 1)
        self.assertTrue(Take.objects.get(track__title="One").loved)
        self.assertEqual(navidrome_sync.push_loved(self.user), 1)
        call.assert_any_call("star", id="s2")

    @patch("listens.navidrome_sync._call", side_effect=fake_navidrome)
    def test_playlist_from_dates(self, call):
        """Playlist from dates."""
        result = navidrome_sync.make_playlist(
            self.user, "March", date(2026, 3, 1), date(2026, 3, 31)
        )

        self.assertEqual(result, (1, 1))
        call.assert_any_call("createPlaylist", name="March", songId=["s2"])

    @patch("listens.tasks.love_on_lastfm_job.delay")
    def test_love_is_sent_only_when_chosen(self, delay):
        """Love is sent only when chosen."""
        from integrations.models import SyncSettings  # noqa: PLC0415

        track = Track.objects.get(title="One")
        with self.captureOnCommitCallbacks(execute=True):
            take = Take.objects.create(user=self.user, track=track, loved=True)
        delay.assert_not_called()

        SyncSettings.objects.create(user=self.user, lastfm_love=True)
        with self.captureOnCommitCallbacks(execute=True):
            take.save()
        delay.assert_called_once_with(take.pk)

    def test_lists_page_shows_saved_views_as_smart_lists(self):
        """Lists page shows saved views as smart lists."""
        SavedView.objects.create(
            user=self.user,
            media_type="movie",
            name="Unwatched classics",
            url="/listener/movie?status=Planning",
        )
        self.client.force_login(self.user)

        self.assertContains(self.client.get(reverse("lists")), "Unwatched classics")
