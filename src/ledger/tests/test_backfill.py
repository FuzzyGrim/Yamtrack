from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone

from app.models import TV, Episode, Item, MediaTypes, Movie, Season, Sources, Status
from ledger import backfill
from ledger.models import Experience, Opinion, Progress


class BackfillTests(TestCase):
    """Yamtrack rows land in the ledger once."""

    def setUp(self):
        """Create a user with a movie and a watched episode."""
        self.user = get_user_model().objects.create_user("u", password="p")  # noqa: S106
        self.movie_item = Item.objects.create(
            media_id="5", source=Sources.TMDB, media_type=MediaTypes.MOVIE, title="M"
        )
        Movie.objects.create(
            item=self.movie_item,
            user=self.user,
            score=Decimal("9.0"),
            status=Status.COMPLETED.value,
            end_date=timezone.now(),
            notes="great",
        )
        tv_item = Item.objects.create(
            media_id="1", source=Sources.TMDB, media_type=MediaTypes.TV, title="S"
        )
        season_item = Item.objects.create(
            media_id="1",
            source=Sources.TMDB,
            media_type=MediaTypes.SEASON,
            title="S",
            season_number=1,
        )
        ep_item = Item.objects.create(
            media_id="1",
            source=Sources.TMDB,
            media_type=MediaTypes.EPISODE,
            title="S",
            season_number=1,
            episode_number=1,
        )
        # bulk_create skips Yamtrack's save() side effects (provider calls)
        tv = TV.objects.bulk_create(
            [TV(item=tv_item, user=self.user, status=Status.IN_PROGRESS.value)]
        )[0]
        season = Season.objects.bulk_create(
            [
                Season(
                    item=season_item,
                    user=self.user,
                    related_tv=tv,
                    status=Status.IN_PROGRESS.value,
                )
            ]
        )[0]
        Episode.objects.bulk_create(
            [Episode(item=ep_item, related_season=season, end_date=timezone.now())]
        )

    def test_rating_mapping(self):
        """Scores map to half-stars."""
        self.assertEqual(backfill.rating_from_score(Decimal("9.0")), Decimal("4.5"))
        self.assertEqual(backfill.rating_from_score(Decimal("7.0")), Decimal("3.5"))
        self.assertEqual(backfill.rating_from_score(Decimal(10)), Decimal(5))
        self.assertIsNone(backfill.rating_from_score(Decimal(0)))

    def test_backfill_copies_and_is_idempotent(self):
        """Running twice leaves the same rows."""
        backfill.run()
        snapshot = (
            Progress.objects.count(),
            Opinion.objects.count(),
            Experience.objects.count(),
        )
        backfill.run()
        self.assertEqual(
            snapshot,
            (
                Progress.objects.count(),
                Opinion.objects.count(),
                Experience.objects.count(),
            ),
        )
        self.assertEqual(snapshot, (2, 1, 2))
        op = Opinion.objects.get()
        self.assertEqual(op.rating, Decimal("4.5"))
        self.assertEqual(op.review_md, "great")
        self.assertEqual(Experience.objects.filter(part__isnull=False).count(), 1)

    def test_clearing_a_date_reaches_the_journal_copy(self):
        """The copy follows later edits of the tracker entry."""
        backfill.run()
        Movie.objects.filter(user=self.user).update(end_date=None)

        backfill.run()

        movie = Movie.objects.get(user=self.user)
        copy = Experience.objects.get(source_ref=f"Movie:{movie.pk}")
        self.assertIsNone(copy.ended_at)
