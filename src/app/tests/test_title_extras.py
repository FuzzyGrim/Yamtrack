from datetime import UTC, datetime, timedelta
from io import BytesIO
from unittest import mock

from django.contrib.auth import get_user_model
from django.contrib.auth.models import AnonymousUser
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from PIL import Image

from app import alias_rules, title_extras
from app.models import (
    TV,
    Attachment,
    Episode,
    Game,
    Item,
    Movie,
    Season,
    Sources,
    Status,
)
from app.providers import services
from catalog.backfill import work_for_item
from catalog.models import Kind, Work
from listens.models import Artist, Listen
from relations.models import Relation


def item(media_type, media_id="1", title="T", **extra):
    """Make a manual item."""
    return Item.objects.create(
        media_id=media_id,
        source=Sources.MANUAL.value,
        media_type=media_type,
        title=title,
        image="http://example.com/i.jpg",
        **extra,
    )


def heard(user, when, track="Song", release=""):
    """Make a listen."""
    return Listen.objects.create(
        user=user,
        listened_at=when,
        artist="A",
        track=track,
        release=release,
        name_key=f"a|{track.lower()}",
    )


class TitleExtrasTests(TestCase):
    """Story row, soundtrack and play listens, ratings, sources, attachments."""

    def setUp(self):
        """One user with a public profile."""
        self.user = get_user_model().objects.create_user(
            username="u",
            password="p",  # noqa: S106
        )
        self.user.profile_private = False
        self.user.save(update_fields=["profile_private"])

    def game(self):
        """Track a game and give it a work."""
        row = item("game")
        Game.objects.create(user=self.user, item=row, status=Status.PLANNING.value)
        return row, work_for_item(row)

    def test_story_row_counts_soundtrack_listens_and_hides_music(self):
        """Story row counts soundtrack listens and hides music."""
        row, work = self.game()
        album = Work.objects.create(kind=Kind.ALBUM, title="OST")
        Relation.objects.create(from_work=work, to_work=album, type="soundtrack")
        heard(self.user, timezone.now(), release="ost")

        story = title_extras.context(self.user, self.user, row)["story"]
        self.assertEqual((story[0]["label"], story[0]["listens"]), ("Soundtrack", 1))

        self.user.public_off = ["music"]
        visitor = title_extras.context(self.user, AnonymousUser(), row)["story"]
        self.assertNotIn("listens", visitor[0])

    def test_listens_on_played_days(self):
        """Listens on played days."""
        row, work = self.game()
        start = datetime(2026, 12, 1, 20, 0, tzinfo=UTC)
        work.experiences.create(
            user=self.user, started_at=start, ended_at=start + timedelta(hours=2)
        )
        heard(self.user, start + timedelta(hours=1), track="In")
        heard(self.user, start + timedelta(hours=5), track="Out")

        playing = title_extras.context(self.user, self.user, row)["playing"]

        self.assertEqual([t["track"] for t in playing["tracks"]], ["In"])

    def show(self):
        """Track a show with two rated episodes."""
        row = item("tv")
        tv = TV.objects.create(user=self.user, item=row, status=Status.PLANNING.value)
        season = Season.objects.create(
            user=self.user,
            item=item("season", season_number=1),
            related_tv=tv,
            status=Status.PLANNING.value,
        )
        for number, score in ((1, 6), (2, 9)):
            Episode.objects.bulk_create(
                [
                    Episode(
                        item=item("episode", season_number=1, episode_number=number),
                        related_season=season,
                        score=score,
                    )
                ]
            )
        return row

    def test_heat_map_and_curve(self):
        """Heat map and curve."""
        ratings = title_extras.context(self.user, self.user, self.show())["ratings"]

        self.assertEqual(ratings["heat"][0]["average"], 7.5)
        self.assertEqual(ratings["curve"]["points"], "0.0,48.0 600.0,12.0")

    def test_ratings_hidden_from_visitors_when_switched_off(self):
        """Ratings hidden from visitors when switched off."""
        row = self.show()
        self.user.public_off = ["ratings"]

        data = title_extras.context(self.user, AnonymousUser(), row)

        self.assertNotIn("ratings", data)

    def test_source_of_a_number(self):
        """Source of a number."""
        row, _work = self.game()
        game = Game.objects.get(item=row)
        game.increase_progress()
        self.assertEqual(title_extras.source_of(game, "progress"), "live")

        game.progress = 500
        game._change_reason = "import"
        game.save()
        self.assertEqual(title_extras.source_of(game, "progress"), "import")

    def test_webhook_history_is_live(self):
        """Webhook history is live."""
        from app.apps import mark_live  # noqa: PLC0415

        record = mock.Mock(history_change_reason=None)
        context = mock.Mock()
        context.request.path_info = "/webhook/jellyfin/x"
        with mock.patch(
            "simple_history.models.HistoricalRecords.context", context, create=True
        ):
            mark_live(None, record)

        self.assertEqual(record.history_change_reason, "live")

    def test_attachment_checks_type_and_privacy(self):
        """Attachment checks type and privacy."""
        row, _work = self.game()
        self.client.force_login(self.user)
        url = reverse("ml_attach", args=[row.id])
        fake = SimpleUploadedFile("x.png", b"<svg onload=alert(1)>", "image/png")
        self.client.post(url, {"image": fake})
        self.assertFalse(Attachment.objects.exists())

        buffer = BytesIO()
        Image.new("RGB", (2, 2)).save(buffer, "PNG")
        real = SimpleUploadedFile("x.png", buffer.getvalue(), "image/png")
        self.client.post(url, {"image": real, "text": "boss"})
        shot = Attachment.objects.get()
        self.client.logout()
        address = reverse("ml_attachment", args=[shot.pk])
        self.assertEqual(self.client.get(address)["Content-Type"], "image/png")

        self.user.public_off = ["notes"]
        self.user.save(update_fields=["public_off"])
        self.assertEqual(self.client.get(address).status_code, 404)

    def test_private_title_page_renders_tracked_and_untracked(self):
        """Private title page renders tracked and untracked."""
        self.client.force_login(self.user)
        data = {
            "media_id": "9",
            "source": "tmdb",
            "media_type": "movie",
            "title": "Film",
            "image": "http://example.com/i.jpg",
            "max_progress": 1,
            "related": {},
            "details": {"director": ["Sam Doe"]},
        }
        url = reverse("media_details", args=["tmdb", "movie", "9", "film"])
        with mock.patch.object(services, "get_media_metadata", return_value=data):
            self.assertEqual(self.client.get(url).status_code, 200)

            row = Item.objects.create(
                media_id="9",
                source="tmdb",
                media_type="movie",
                title="Film",
                image="http://example.com/i.jpg",
            )
            Movie.objects.bulk_create(
                [Movie(user=self.user, item=row, score=8, status="Planning")]
            )
            page = self.client.get(url)

        self.assertContains(page, "Sam Doe")
        self.assertContains(page, "Add a quote, screenshot or voice note")

    def test_alias_rule_merges_the_other_artist(self):
        """Alias rule merges the other artist."""
        keep = Artist.objects.create(user=self.user, name="Kheaa", key="kheaa")
        Artist.objects.create(user=self.user, name="Khea", key="khea")

        alias_rules.add_rule(self.user, "Khea", keep)

        keep.refresh_from_db()
        self.assertEqual(Artist.objects.count(), 1)
        self.assertIn("Khea", keep.aliases)
        self.client.force_login(self.user)
        self.assertContains(self.client.get(reverse("ml_alias_rules")), "Khea")

    def test_public_title_page_shows_the_blocks(self):
        """Public title page shows the blocks."""
        row, work = self.game()
        album = Work.objects.create(kind=Kind.ALBUM, title="The OST")
        Relation.objects.create(from_work=work, to_work=album, type="soundtrack")

        response = self.client.get(reverse("public_title", args=["u", row.id]))

        self.assertContains(response, "The OST")
        self.assertNotContains(response, "Add a quote")
