from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings

from app.mixins import disable_fetch_releases
from app.models import TV, Item, Movie
from catalog.models import ExternalId, Kind, Work
from ownership import jellyfin, state
from ownership.models import Availability


class JellyfinMirrorTests(TestCase):
    """Mirror writes availability only."""

    def setUp(self):
        """Create a user and a movie with a TMDB id."""
        self.user = get_user_model().objects.create_user("u", password="p")  # noqa: S106
        self.work = Work.objects.create(kind=Kind.MOVIE, title="M")
        ExternalId.objects.create(work=self.work, namespace="tmdb:movie", value="5")

    def test_mirror_matches_and_never_means_owned(self):
        """A server item matches by TMDB id and is not ownership."""
        items = [
            {"Id": "a", "Type": "Movie", "ProviderIds": {"Tmdb": "5"}},
            {"Id": "b", "Type": "Movie", "ProviderIds": {"Tmdb": "999"}},
        ]
        result = jellyfin.mirror(items, self.user, lists=False)
        self.assertEqual(
            result, {"matched": 1, "unmatched": 1, "removed": 0, "listed": 0}
        )
        self.assertFalse(state.state(self.user, self.work)["owned"])
        self.assertEqual(Availability.objects.count(), 1)

    def test_removed_from_server_is_dropped(self):
        """An item no longer on the server loses its availability row."""
        item = {"Id": "a", "Type": "Movie", "ProviderIds": {"Tmdb": "5"}}
        jellyfin.mirror([item], self.user, lists=False)
        result = jellyfin.mirror([], self.user, lists=False)
        self.assertEqual(result["removed"], 1)
        self.assertEqual(Availability.objects.count(), 0)


def _fake_metadata(_media_type, media_id, _source):
    return {"title": f"Title {media_id}", "image": ""}


class JellyfinAvailableTests(TestCase):
    """Server titles you do not track become Available, not planned."""

    def setUp(self):
        """Create a user."""
        self.user = get_user_model().objects.create_user("u", password="p")  # noqa: S106

    def test_untracked_titles_are_listed_as_available(self):
        """A server title with no entry gets one, as Available, never Planning."""
        items = [
            {"Id": "a", "Type": "Movie", "ProviderIds": {"Tmdb": "7"}},
            {"Id": "b", "Type": "Series", "ProviderIds": {"Tmdb": "8"}},
            {"Id": "c", "Type": "Movie", "ProviderIds": {}},
        ]
        made = jellyfin.list_available(self.user, items, _fake_metadata)
        self.assertEqual(made, 2)
        self.assertEqual(
            set(Movie.objects.filter(user=self.user).values_list("status", flat=True)),
            {"Available"},
        )
        self.assertEqual(TV.objects.get(user=self.user).status, "Available")
        again = jellyfin.list_available(self.user, items, _fake_metadata)
        self.assertEqual(again, 0)

    def test_tracked_titles_keep_their_status(self):
        """A title you already track is left alone."""
        item = Item.objects.create(
            media_id="7",
            source="tmdb",
            media_type="movie",
            title="Seven",
            image="none",
        )
        with disable_fetch_releases():
            Movie.objects.create(item=item, user=self.user, status="Planning")
        items = [{"Id": "a", "Type": "Movie", "ProviderIds": {"Tmdb": "7"}}]
        self.assertEqual(jellyfin.list_available(self.user, items, _fake_metadata), 0)
        self.assertEqual(Movie.objects.get(user=self.user).status, "Planning")

    def test_lookup_failure_skips_the_title(self):
        """A provider error skips one title, not the whole run."""

        def boom(*_a, **_k):
            msg = "down"
            raise RuntimeError(msg)

        items = [{"Id": "a", "Type": "Movie", "ProviderIds": {"Tmdb": "7"}}]
        self.assertEqual(jellyfin.list_available(self.user, items, boom), 0)

    @override_settings(ML_JELLYFIN_LISTS=False)
    def test_setting_turns_listing_off(self):
        """ML_JELLYFIN_LISTS=false leaves the lists alone."""
        items = [{"Id": "a", "Type": "Movie", "ProviderIds": {"Tmdb": "7"}}]
        result = jellyfin.mirror(items, self.user)
        self.assertEqual(result["listed"], 0)
