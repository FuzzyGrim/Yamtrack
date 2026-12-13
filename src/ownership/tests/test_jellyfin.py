from django.contrib.auth import get_user_model
from django.test import TestCase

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
        result = jellyfin.mirror(items, self.user)
        self.assertEqual(result, {"matched": 1, "unmatched": 1, "removed": 0})
        self.assertFalse(state.state(self.user, self.work)["owned"])
        self.assertEqual(Availability.objects.count(), 1)

    def test_removed_from_server_is_dropped(self):
        """An item no longer on the server loses its availability row."""
        item = {"Id": "a", "Type": "Movie", "ProviderIds": {"Tmdb": "5"}}
        jellyfin.mirror([item], self.user)
        result = jellyfin.mirror([], self.user)
        self.assertEqual(result["removed"], 1)
        self.assertEqual(Availability.objects.count(), 0)
