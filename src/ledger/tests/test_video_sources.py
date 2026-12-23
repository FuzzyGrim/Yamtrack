from unittest import mock

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings

from ledger import video


class VideoSourceTests(TestCase):
    """Vimeo, Twitch and yt-dlp links, with canned replies."""

    def setUp(self):
        """Create a user."""
        self.user = get_user_model().objects.create_user("v", password="p")  # noqa: S106

    def test_vimeo(self):
        """The oEmbed reply names the video and its channel."""
        with mock.patch.object(video.requests, "get") as get:
            get.return_value.json.return_value = {
                "title": "Film",
                "author_name": "Maker",
                "author_url": "https://vimeo.com/maker",
            }
            work = video.add_video(self.user, "https://vimeo.com/123456")
            video.add_video(self.user, "https://player.vimeo.com/video/123456")
        get.assert_called_once()
        self.assertEqual(work.external_ids.get().namespace, "vimeo")
        self.assertEqual(work.relations_in.get().from_work.title, "Maker")

    @override_settings(IGDB_ID="id", IGDB_SECRET="s")  # noqa: S106
    def test_twitch_clip(self):
        """Clips use the Helix clips route with the app token."""
        with (
            mock.patch.object(video.igdb, "get_access_token", return_value="t"),
            mock.patch.object(video.requests, "get") as get,
        ):
            get.return_value.json.return_value = {
                "data": [{"title": "Play", "broadcaster_name": "Streamer"}]
            }
            work = video.add_video(
                self.user, "https://www.twitch.tv/streamer/clip/Good-Slug"
            )
        self.assertEqual(work.title, "Play")
        self.assertTrue(get.call_args.args[0].endswith("/helix/clips"))

    def test_other_sites_need_ytdlp(self):
        """Without the program, and for any unlisted host, the link is refused."""
        for url in (
            "https://nebula.tv/videos/x",
            "http://127.0.0.1/videos/1",
            "file:///etc/passwd",
        ):
            with self.subTest(url=url), self.assertRaises(video.VideoError):
                video.add_video(self.user, url)

    @override_settings(ML_YTDLP_CMD="yt-dlp")
    def test_ytdlp(self):
        """The link follows a double dash, so it is never read as an option."""
        with mock.patch.object(video.subprocess, "run") as run:
            run.return_value.stdout = '{"title": "Talk"}'
            work = video.add_video(self.user, "https://www.ted.com/talks/x")
        self.assertEqual(work.title, "Talk")
        self.assertEqual(
            run.call_args.args[0][-2:], ["--", "https://www.ted.com/talks/x"]
        )
