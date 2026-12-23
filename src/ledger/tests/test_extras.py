"""What next, parity, courses, playlists and the second backup folder."""

import tempfile
from pathlib import Path

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse

from catalog.models import Kind, Work
from ledger import diary, parity, policy, services, suggest, video
from ledger.models import Progress
from social import wants

FEED = b"""<feed xmlns:yt="http://www.youtube.com/xml/schemas/2015"
 xmlns="http://www.w3.org/2005/Atom"><title>Talks</title>
 <author><name>Chan</name></author>
 <entry><yt:videoId>dQw4w9WgXcQ</yt:videoId><title>One</title>
 <author><name>Chan</name><uri>https://www.youtube.com/channel/UCabc</uri></author>
 </entry></feed>"""


class ExtraTests(TestCase):
    """The new pages and helpers."""

    def setUp(self):
        """Log a user in."""
        self.user = get_user_model().objects.create_user("x", password="x")  # noqa: S106
        self.client.force_login(self.user)

    def test_what_next_leaves_out_started_works(self):
        """Wanted and planned works show; started ones do not."""
        wanted = Work.objects.create(kind=Kind.GAME, title="Wanted")
        seen = Work.objects.create(kind=Kind.GAME, title="Seen")
        wants.add_want(self.user, wanted)
        wants.add_want(self.user, seen)
        services.log_experience(self.user, seen)
        rows = suggest.what_next(self.user)
        self.assertEqual([r["work"] for r in rows], [wanted])
        self.assertContains(self.client.get(reverse("ml_what_next")), "Wanted")

    def test_parity_report(self):
        """Titles held here are found; the rest are listed; junk is refused."""
        work = Work.objects.create(kind=Kind.MOVIE, title="Arrival")
        services.log_experience(self.user, work)
        upload = SimpleUploadedFile("l.csv", b"Name,Year\nARRIVAL,2016\nDune,2021\n")
        response = self.client.post(reverse("ml_parity"), {"file": upload})
        self.assertEqual(response.context["report"]["missing"], ["Dune"])
        xml = b"<x><anime><series_title>Mushishi</series_title></anime></x>"
        self.assertEqual(parity.titles_in(xml), ["Mushishi"])
        with self.assertRaises(ValueError):
            parity.titles_in(b"a,b\n1,2\n")

    def test_courses(self):
        """A course is added once and planned."""
        for _ in range(2):
            self.client.post(reverse("ml_courses"), {"title": "Compilers"})
        self.assertEqual(Work.objects.filter(kind=Kind.COURSE).count(), 1)
        self.assertContains(self.client.get(reverse("ml_courses")), "Compilers")

    def test_playlist(self):
        """A playlist link brings its videos once, under playlist and channel."""
        url = "https://www.youtube.com/playlist?list=PL1234567890"
        self.assertIsNone(video.feed_ref("https://youtu.be/dQw4w9WgXcQ"))
        for _ in range(2):
            video.add_feed(self.user, url, lambda *_: FEED)
        self.assertEqual(Progress.objects.count(), 1)
        row = diary.videos(self.user)[0]
        self.assertEqual((row.playlist, row.channel), ("Talks", "Chan"))
        with self.assertRaises(video.VideoError):
            video.add_feed(self.user, url, lambda *_: b"<oops")

    def test_backup_copy(self):
        """copy_to gets the zip and checksum and is pruned like the first folder."""
        with tempfile.TemporaryDirectory() as tmp:
            job = {
                "name": "n",
                "what": ["exports"],
                "where": f"{tmp}/a",
                "copy_to": f"{tmp}/b",
                "keep": 1,
            }
            run = policy.run_job(job)
            self.assertTrue(run.ok, run.detail)
            self.assertEqual(len(list(Path(f"{tmp}/b").iterdir())), 2)
            job["copy_require_mountpoint"] = True
            self.assertFalse(policy.run_job(job).ok)

    def test_plugin_page_lists_the_sample(self):
        """The sample plugin is valid and listed."""
        examples = Path(__file__).resolve().parents[3] / "docs" / "examples"
        with override_settings(ML_PLUGIN_DIR=str(examples)):
            response = self.client.get(reverse("ml_plugins"))
        self.assertContains(response, "hello")
        self.assertContains(response, "not approved")

    def test_default_source_preference(self):
        """Only a listed source is used."""
        from app import config  # noqa: PLC0415

        self.assertEqual(
            config.get_default_source_name("anime", {"anime": "anilist"}).value,
            "anilist",
        )
        self.assertEqual(
            config.get_default_source_name("anime", {"anime": "igdb"}).value, "mal"
        )
        self.client.post(reverse("preferences"), {"source_anime": "anilist"})
        self.user.refresh_from_db()
        self.assertEqual(self.user.default_sources, {"anime": "anilist"})
        self.assertContains(
            self.client.get(reverse("preferences")), 'name="source_book"'
        )
