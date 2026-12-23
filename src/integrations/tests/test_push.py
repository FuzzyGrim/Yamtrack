from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.urls import reverse

from app.mixins import disable_fetch_releases
from app.models import Item, MediaTypes, Movie, Sources, Status
from catalog.models import ExternalId, Kind, Work
from integrations import push
from integrations.models import SyncSettings
from integrations.webhooks.jellyfin import JellyfinWebhookProcessor
from relations.models import Franchise, FranchiseMembership

JELLYFIN = {
    "JELLYFIN_URL": "http://jf",
    "JELLYFIN_NOW_KEY": "k",
    "JELLYFIN_API_KEY": "k",
    "ML_JELLYFIN_USERS": "joy:pusher",
}


def jf_get(path, **_params):
    """Jf get."""
    if path == "/Users":
        return [{"Name": "joy", "Id": "u1"}]
    return {"Items": [{"Id": "m1", "ProviderIds": {"Tmdb": "5"}, "UserData": {}}]}


@override_settings(**JELLYFIN)
class PushTests(TestCase):
    """Pushtests."""

    def setUp(self):
        """Create the fixtures."""
        cache.clear()
        self.user = get_user_model().objects.create_user(
            username="pusher",
            password="pw",  # noqa: S106
        )
        self.item = Item.objects.create(
            media_id="5",
            source=Sources.TMDB.value,
            media_type=MediaTypes.MOVIE.value,
            title="Five",
            image="x",
        )

    def watch(self):
        """Watch."""
        with (
            disable_fetch_releases(),
            patch(
                "app.providers.services.get_media_metadata",
                return_value={"max_progress": 1},
            ),
            self.captureOnCommitCallbacks(execute=True),
        ):
            return Movie.objects.create(
                user=self.user, item=self.item, status=Status.COMPLETED.value
            )

    @patch("integrations.push.push_watched.delay")
    def test_off_by_default_and_queued_once_chosen(self, delay):
        """Off by default and queued once chosen."""
        self.watch()
        delay.assert_not_called()

        SyncSettings.objects.create(user=self.user, jellyfin_push=True)
        movie = self.watch()
        delay.assert_called_once_with("movie", movie.pk)

    @patch("integrations.push._jf_post")
    @patch("integrations.imports.jellyfin._get", side_effect=jf_get)
    def test_marks_jellyfin_and_ignores_the_echo(self, _get, post):
        """Marks jellyfin and ignores the echo."""
        SyncSettings.objects.create(user=self.user, jellyfin_push=True)
        with patch("integrations.push.push_watched.delay"):
            movie = self.watch()

        self.assertEqual(push.push_watched("movie", movie.pk), ["jellyfin"])
        post.assert_called_once_with("/Users/u1/PlayedItems/m1")

        self.user.jellyfin_mark_played_enabled = True
        with patch.object(JellyfinWebhookProcessor, "_process_media") as process:
            JellyfinWebhookProcessor().process_payload(
                {"Event": "MarkPlayed", "Item": {"Id": "m1"}}, self.user
            )
        process.assert_not_called()

    @patch("integrations.push.api_request")
    def test_trakt_keeps_the_new_refresh_token(self, request):
        """Trakt keeps the new refresh token."""
        request.side_effect = [{"access_token": "a", "refresh_token": "r2"}, {}]
        prefs = SyncSettings.objects.create(
            user=self.user, tokens={"trakt": push.helpers.encrypt("r1")}
        )
        with patch("integrations.push.push_watched.delay"):
            movie = self.watch()

        self.assertTrue(push.to_trakt(prefs, movie))

        body = request.call_args.kwargs["params"]
        self.assertEqual(body["movies"][0]["ids"], {"tmdb": 5})
        self.assertEqual(push.helpers.decrypt(prefs.tokens["trakt"]), "r2")

    @patch("integrations.push.requests.request")
    def test_franchise_becomes_a_collection(self, request):
        """Franchise becomes a collection."""
        work = Work.objects.create(kind=Kind.MOVIE, title="Five")
        ExternalId.objects.create(work=work, namespace="tmdb:movie", value="5")
        franchise = Franchise.objects.create(name="Saga")
        FranchiseMembership.objects.create(franchise=franchise, work=work)
        movie = {"Id": "m1", "Type": "Movie", "ProviderIds": {"Tmdb": "5"}}
        request.return_value.json.side_effect = [{"Items": [movie]}, {"Items": []}]

        self.assertEqual(push.franchise_to_collection(franchise), 1)

        method, url = request.call_args.args
        self.assertEqual((method, url), ("post", "http://jf/Collections"))
        self.assertEqual(request.call_args.kwargs["params"]["ids"], "m1")

    def test_settings_page_saves_choices(self):
        """Settings page saves choices."""
        self.client.force_login(self.user)
        url = reverse("sync_settings")
        self.assertContains(self.client.get(url), "jellyfin_push")

        self.client.post(url, {"jellyfin_push": "on", "navidrome_loved": "both"})

        prefs = SyncSettings.objects.get(user=self.user)
        self.assertTrue(prefs.jellyfin_push)
        self.assertFalse(prefs.trakt_push)
        self.assertEqual(prefs.navidrome_loved, "both")

    @patch("integrations.webhooks.kodi.JellyfinWebhookProcessor.process_payload")
    def test_kodi_webhook_takes_the_jellyfin_shape(self, process):
        """Kodi webhook takes the jellyfin shape."""
        url = reverse("kodi_webhook", args=[self.user.token])
        payload = {
            "Event": "Stop",
            "Item": {"Type": "Movie", "ProviderIds": {"tmdb": 5}},
        }

        response = self.client.post(url, payload, content_type="application/json")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            process.call_args.args[0]["Item"]["ProviderIds"], {"Tmdb": "5"}
        )
        bad = self.client.post(url, "nope", content_type="application/json")
        self.assertEqual(bad.status_code, 400)
