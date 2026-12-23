from django.contrib.auth import get_user_model
from django.test import TestCase

from listens import covers
from listens.models import Artist, Release
from listens.views import cover_ids


class AlbumCoverTests(TestCase):
    """Top albums find their cover."""

    def test_album_matches_by_title_and_artist(self):
        """A release key holds more than the title, so the title must match."""
        user = get_user_model().objects.create_user("u", password="p")  # noqa: S106
        artist = Artist.objects.create(user=user, key="radiohead", name="Radiohead")
        release = Release.objects.create(
            user=user, key="radiohead|in rainbows", title="In Rainbows"
        )
        release.artists.add(artist)

        rows = cover_ids(
            user, [{"release": "In Rainbows", "artist": "Radiohead"}], "album"
        )

        self.assertEqual(rows[0]["cover_id"], release.pk)

    def test_copy_without_art_borrows_from_its_twin(self):
        """The same album imported twice shows one cover on both."""
        user = get_user_model().objects.create_user("u", password="p")  # noqa: S106
        Release.objects.create(user=user, key="a|x", title="X", nav_id="abc")
        bare = Release.objects.create(user=user, key="b|x", title="x")

        covers.borrow(bare)

        self.assertEqual(bare.nav_id, "abc")
