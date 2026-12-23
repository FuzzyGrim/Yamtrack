"""A visitor gets the owner's pages to read: no forms, nothing private."""

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from app.models import Item, MediaTypes, Movie, Sources, Status
from app.public import _public_art
from listens.ingest import record
from listens.models import Take, Track


class ReadOnlyTests(TestCase):
    """What a signed-out visitor sees."""

    def setUp(self):
        """One public profile with a movie, a listen and two takes."""
        self.user = get_user_model().objects.create_user("joy")
        self.user.profile_private = False
        self.user.save()
        for number, title in enumerate(("Song A", "Song B")):
            record(
                self.user,
                "test",
                str(number),
                timezone.now(),
                "Artist A",
                title,
                release="Album A",
            )
        self.track, self.other = Track.objects.filter(user=self.user).order_by("title")
        Take.objects.create(
            user=self.user,
            track=self.track,
            text="shared words",
            visibility="public",
        )
        Take.objects.create(user=self.user, track=self.other, text="secret words")
        item = Item.objects.create(
            media_id="1",
            source=Sources.MANUAL.value,
            media_type=MediaTypes.MOVIE.value,
            title="Film",
            image="http://example.com/a.jpg",
        )
        Movie.objects.bulk_create(
            [Movie(item=item, user=self.user, status=Status.COMPLETED.value)]
        )
        self.item = item

    def get(self, name, *args):
        """Open a page signed out and expect it to load."""
        response = self.client.get(reverse(name, args=["joy", *args]))
        self.assertEqual(response.status_code, 200, name)
        return response.content.decode()

    def test_music_pages_are_readable_and_formless(self):
        """Every music page opens, with nothing to submit."""
        for name in ("ml_music", "ml_artists", "ml_albums", "ml_songs"):
            self.assertNotIn('method="post"', self.get(name), name)
        page = self.get("ml_track_page", self.track.pk)
        self.assertNotIn('method="post"', page)
        self.assertIn("shared words", page)

    def test_only_public_commentary_shows(self):
        """A take stays private until its owner makes it public."""
        page = self.get("ml_commentary")
        self.assertIn("shared words", page)
        self.assertNotIn("secret words", page)
        self.assertNotIn("secret words", self.get("ml_track_page", self.other.pk))

    def test_cards_lead_to_the_public_title_page(self):
        """A visitor is never sent to the sign-in page from a card."""
        link = reverse("public_title", args=["joy", self.item.pk])
        self.assertIn(link, self.get("public_home"))
        self.assertIn("Film", self.get("public_title", self.item.pk))

    def test_now_playing_art_is_loadable(self):
        """A visitor gets the public cover address, never the signed-in one."""
        items = [{"art": "/ml/now/art/cover/7"}, {"art": "/ml/now/art/nd/x"}]
        _public_art(self.user, items)
        self.assertEqual(items[0]["art"], reverse("ml_cover", args=["joy", 7]))
        self.assertEqual(items[1]["art"], "")

    def test_sidebar_has_icons_and_marks_music(self):
        """The visitor sidebar is grouped like the owner's one."""
        page = self.get("ml_music")
        self.assertIn(reverse("medialist", args=["joy", "movie"]), page)
        self.assertNotIn(reverse("lists"), page)

    def test_private_profile_is_hidden(self):
        """A private profile offers nothing."""
        self.user.profile_private = True
        self.user.save()
        for name in ("ml_music", "ml_artists", "ml_commentary"):
            response = self.client.get(reverse(name, args=["joy"]))
            self.assertEqual(response.status_code, 404, name)
