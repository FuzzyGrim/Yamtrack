from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from app.models import Item, MediaTypes, Movie, Sources, Status
from listens.models import Listen


class ActivityPagesTests(TestCase):
    """Journal, work history, Home and the List view render the activity."""

    def setUp(self):
        """Track one finished movie with a comment."""
        credentials = {"username": "test", "password": "12345"}
        self.user = get_user_model().objects.create_user(**credentials)
        self.client.login(**credentials)
        item = Item.objects.create(
            media_id="238",
            source=Sources.TMDB.value,
            media_type=MediaTypes.MOVIE.value,
            title="Test Movie",
            image="http://example.com/image.jpg",
        )
        movie = Movie(
            item=item,
            user=self.user,
            status=Status.COMPLETED.value,
            notes="Loved the ending",
        )
        movie._history_user = self.user
        movie.save()

    def test_comment_text_in_journal_home_and_work_history(self):
        """The comment itself is shown, not a label about it."""
        history = reverse("history_modal", args=["tmdb", "movie", "238"])
        for url in (reverse("journal"), history):
            response = self.client.get(url)
            self.assertContains(response, "Loved the ending")
            self.assertNotContains(response, "Added notes")

    def test_listens_roll_up_per_day(self):
        """Three listens on one day are one entry."""
        now = timezone.now()
        for n in range(3):
            Listen.objects.create(
                user=self.user, artist="A", track=f"Song {n}", listened_at=now
            )
        for url in (reverse("journal"), reverse("home")):
            self.assertContains(self.client.get(url), "Listened to 3 tracks", 1)

    def test_shell_has_rail_and_bottom_bar(self):
        """Every page carries the rail toggle and the phone bar."""
        response = self.client.get(reverse("home"))
        self.assertContains(response, "ml-rail-toggle")
        self.assertContains(response, "ml-bottombar")

    def test_list_view_has_column_picker_and_density(self):
        """The List layout has the controls, the grid does not."""
        url = reverse("medialist", args=["test", "movie"])
        response = self.client.get(url + "?layout=table")
        self.assertContains(response, "Compact rows")
        self.assertContains(response, "ml-columns")
        self.assertNotContains(self.client.get(url + "?layout=grid"), "Compact rows")
