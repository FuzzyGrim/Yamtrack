"""Tests for the Jellyfin watch-history importer."""

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.utils import timezone

from app.models import Item
from integrations.imports import jellyfin
from integrations.imports.helpers import MediaImportError
from integrations.models import Removed


class JellyfinImportTests(TestCase):
    """The importer needs a configured server and a tied account."""

    def setUp(self):
        """Create a user."""
        self.user = get_user_model().objects.create_user(username="joy", password="x")  # noqa: S106

    @override_settings(ML_JELLYFIN_USERS="Joy J:joy")
    def test_account_name_comes_from_the_user_map(self):
        """The Jellyfin account is read from ML_JELLYFIN_USERS."""
        self.assertEqual(jellyfin.jellyfin_name(self.user), "Joy J")

    @override_settings(ML_JELLYFIN_USERS="")
    def test_untied_user_has_no_account(self):
        """Without a mapping there is no account."""
        self.assertEqual(jellyfin.jellyfin_name(self.user), "")

    @override_settings(JELLYFIN_URL="", JELLYFIN_NOW_KEY="")
    def test_unconfigured_server_is_an_error(self):
        """No server means a clear import error, not a crash."""
        with self.assertRaises(MediaImportError):
            jellyfin.importer("", self.user, "new")

    def test_a_removed_season_stays_removed_until_played_again(self):
        """A season you deleted is skipped for older plays, not for newer ones."""
        self.user.anime_enabled = False
        item = Item.objects.create(
            media_id="235930",
            source="tmdb",
            media_type="season",
            season_number=2,
            title="Devil May Cry",
            image="x",
        )
        series = {"abc": {"Tmdb": "235930"}}
        play = {
            "Type": "Episode",
            "SeriesId": "abc",
            "ParentIndexNumber": 2,
            "IndexNumber": 1,
        }
        before = timezone.now()
        Removed.remember(self.user, item)

        self.assertTrue(jellyfin._removed_since(self.user, play, series, before))
        self.assertFalse(
            jellyfin._removed_since(self.user, play, series, timezone.now())
        )
        other = play | {"ParentIndexNumber": 1}
        self.assertFalse(jellyfin._removed_since(self.user, other, series, before))
