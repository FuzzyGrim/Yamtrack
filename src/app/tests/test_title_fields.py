from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from app import platforms
from app.models import Game, Item, MediaTypes, Sources, Status, TitleNote
from catalog.models import Work
from ledger.models import Fit
from ownership.models import Possession
from social.models import EntryShare

META = {
    "media_id": "7",
    "source": "igdb",
    "media_type": "game",
    "title": "Designer City 2",
    "image": "http://example.com/a.jpg",
    "max_progress": None,
    "details": {"platforms": ["PC (Microsoft Windows)"]},
}


@patch("app.providers.services.get_media_metadata", return_value=META)
class TitleFieldsTests(TestCase):
    """Every extra value can be set from the add and edit screens."""

    def setUp(self):
        """Log in."""
        self.user = get_user_model().objects.create_user("joy")
        self.client.force_login(self.user)

    def save(self, **extra):
        """Post the track form."""
        data = {
            "media_id": "7",
            "source": Sources.IGDB.value,
            "media_type": MediaTypes.GAME.value,
            "status": Status.PLANNING.value,
            "extras": "1",
            **extra,
        }
        return self.client.post(reverse("media_save"), data)

    def game(self):
        """Store and track the game."""
        item = Item.objects.create(
            media_id="7",
            source=Sources.IGDB.value,
            media_type=MediaTypes.GAME.value,
            title="Designer City 2",
            image="http://example.com/a.jpg",
            oses=",windows,",
        )
        return item, Game.objects.create(item=item, user=self.user)

    def test_modal_offers_provider_platforms(self, _meta):
        """The add modal has toggles, prefilled, Android and iOS apart."""
        url = reverse("track_modal", args=["igdb", "game", "7"])
        page = self.client.get(url + "?is_create=1")
        self.assertContains(page, 'value="android"')
        self.assertContains(page, 'value="ios"')
        self.assertContains(page, 'value="windows" checked')

    def test_add_flow_stores_everything(self, _meta):
        """Adding stores platforms, name, cover, year, copy, tags and visibility."""
        self.save(
            os=["android"],
            os_was="windows",
            custom_name="DC2",
            cover="https://example.com/c.jpg",
            year="2018",
            held_add="Google Play",
            pace="slow",
            hidden="on",
            hidden_was="1",
            mood_was="1",
            mood=[Fit.MOODS[0]],
            share_entry="private",
        )
        item = Item.objects.get(media_id="7")
        self.assertEqual(item.oses, ",android,")
        self.assertEqual((item.title, item.image), ("DC2", "https://example.com/c.jpg"))
        work = Work.objects.get(item=item)
        self.assertEqual(work.first_release_date.year, 2018)
        self.assertEqual(Possession.objects.get(work=work).form, "Google Play")
        self.assertEqual(TitleNote.objects.get(item=item).pace, "slow")
        self.assertTrue(Game.objects.get(item=item).hidden)
        self.assertEqual(Fit.objects.get(work=work).moods, [Fit.MOODS[0]])
        self.assertEqual(EntryShare.objects.get(work=work).audience, "private")

    def test_edit_platforms_and_cover_survive_sync(self, _meta):
        """His platforms and cover stay through a sync and the backfill."""
        item, game = self.game()
        self.save(
            instance_id=game.id,
            os=["android", "ios"],
            os_was="windows",
            cover="https://example.com/mine.jpg",
        )
        Item.objects.update_or_create(
            pk=item.pk, defaults={"image": "http://example.com/provider.jpg"}
        )
        item.refresh_from_db()
        self.assertEqual(item.oses, ",android,ios,")
        self.assertEqual(item.image, "https://example.com/mine.jpg")

    def test_deliberately_no_platform(self, _meta):
        """Unticking all is remembered and hides the game from no filter."""
        item, game = self.game()
        self.save(instance_id=game.id, os_was="windows")
        item.refresh_from_db()
        self.assertEqual(item.oses, ",")
        self.assertTrue(Game.objects.filter(platforms.group_q(["pc"])).exists())

    def test_remove_a_copy(self, _meta):
        """Ticking a held copy disposes of it."""
        _item, game = self.game()
        self.save(instance_id=game.id, os_was="windows", os="windows", held_add="Disc")
        copy = Possession.objects.get()
        self.save(
            instance_id=game.id,
            os_was="windows",
            os="windows",
            held_remove=f"p{copy.pk}",
        )
        copy.refresh_from_db()
        self.assertIsNotNone(copy.disposed_on)

    def test_shared_item_is_not_changed(self, _meta):
        """Someone else tracks it too: shared values stay."""
        item, game = self.game()
        other = get_user_model().objects.create_user("other")
        Game.objects.create(item=item, user=other)
        self.save(instance_id=game.id, os=["android"], os_was="windows")
        item.refresh_from_db()
        self.assertEqual(item.oses, ",windows,")

    def test_manual_add_platforms(self, _meta):
        """The manual add page stores platforms."""
        self.client.post(
            reverse("create_entry"),
            {
                "media_type": "game",
                "title": "Homebrew",
                "status": Status.PLANNING.value,
                "extras": "1",
                "os_was": "",
                "os": ["android"],
            },
        )
        self.assertEqual(Item.objects.get(title="Homebrew").oses, ",android,")
