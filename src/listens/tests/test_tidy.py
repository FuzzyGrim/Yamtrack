from datetime import timedelta
from io import StringIO

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase
from django.utils import timezone

from listens import entities, ingest, stats
from listens.models import Listen


class CreditTests(TestCase):
    """Two sources write one play's artists differently."""

    def setUp(self):
        """Create the fixtures."""
        self.user = get_user_model().objects.create_user(
            username="u",
            password="p",  # noqa: S106
        )
        self.now = timezone.now()

    def play(self, source, ref, artist, track, after=0):
        """Play."""
        when = self.now + timedelta(seconds=after)
        return ingest.record(self.user, source, ref, when, artist, track)

    def test_one_shared_artist_is_the_same_play(self):
        """One shared artist is the same play."""
        self.play("navidrome", "1", "A • B", "Song")

        _listen, created = self.play("koito", "2", "A, B", "Song", after=2)

        self.assertFalse(created)

    def test_another_artist_is_another_play(self):
        """Another artist is another play."""
        self.play("navidrome", "1", "A", "Song")

        _listen, created = self.play("koito", "2", "C", "Song", after=2)

        self.assertTrue(created)

    def test_commas_split_only_between_known_artists(self):
        """Commas split only between known artists."""
        entities.artist_for(self.user, "A")
        entities.artist_for(self.user, "B")

        self.assertEqual(entities.credit_artists(self.user, "A, B"), ["A", "B"])
        self.assertEqual(
            entities.credit_artists(self.user, "Earth, Wind & Fire"),
            ["Earth, Wind & Fire"],
        )

    def test_command_merges_old_doubles(self):
        """Command merges old doubles."""
        self.play("navidrome", "1", "A", "Song")
        other, _ = self.play("koito", "2", "Z", "Song", after=1)
        Listen.objects.filter(pk=other.pk).update(artist="B, A")

        call_command("tidy_listens", "--dry-run", stdout=StringIO())
        self.assertEqual(stats.listens(self.user).count(), 2)
        call_command("tidy_listens", stdout=StringIO())

        self.assertEqual(stats.listens(self.user).count(), 1)
        self.assertEqual(stats.listens(self.user).get().sources.count(), 2)
