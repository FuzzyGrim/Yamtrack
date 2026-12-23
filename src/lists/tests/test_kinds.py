from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from app.models import Item, MediaTypes
from listens.models import Track
from lists.models import CustomList, ListSong


class ListKindTests(TestCase):
    """A list of one type takes that type; a playlist takes songs."""

    def setUp(self):
        """One user, a film, a movie list and a playlist."""
        self.user = get_user_model().objects.create_user(username="kinds")
        self.client.force_login(self.user)
        self.movies = CustomList.objects.create(
            owner=self.user, name="Films", kind="movie"
        )
        self.music = CustomList.objects.create(
            owner=self.user, name="Mix", kind="music"
        )
        self.book = Item.objects.create(
            media_id="1",
            source="manual",
            media_type=MediaTypes.BOOK.value,
            title="Book",
            image="https://example.com/a.jpg",
        )

    def test_a_typed_list_refuses_other_types(self):
        """A book cannot go on a movie list."""
        response = self.client.post(
            reverse("list_item_toggle"),
            {"item_id": self.book.id, "custom_list_id": self.movies.id},
        )
        self.assertEqual(response.status_code, 400)
        self.assertFalse(self.movies.items.exists())

    def test_songs_go_on_and_off_a_playlist(self):
        """The same button adds and removes, and the page lists the song."""
        track = Track.objects.create(
            user=self.user, title="Song A", key="a", artist_text="Band"
        )
        data = {"track_id": track.pk, "custom_list_id": self.music.pk}
        self.client.post(reverse("list_song_toggle"), data)
        page = self.client.get(reverse("list_detail", args=[self.music.pk]))
        self.assertContains(page, "Song A")
        self.client.post(reverse("list_song_toggle"), data)
        self.assertFalse(ListSong.objects.exists())

    def test_the_lists_page_filters_by_type(self):
        """Picking a type shows only those lists."""
        page = self.client.get(reverse("lists") + "?kind=music")
        self.assertEqual(
            [x.name for x in page.context["custom_lists"]], [self.music.name]
        )
