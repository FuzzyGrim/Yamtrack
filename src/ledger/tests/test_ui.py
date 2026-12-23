"""Sidebar groups, diary, review text, journal music and the empty-filter fallback."""

from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from catalog.models import Kind, Work
from ledger import richtext
from ledger.models import Experience, Opinion, Progress
from listens.models import Listen


class RichTextTests(TestCase):
    """Only a small safe subset survives."""

    def test_escapes_html_and_allows_basics(self):
        """Tags are escaped; bold, italic, links and quotes work."""
        out = richtext.render("<script>x</script> **b** *i* [t](https://e.com)")
        self.assertNotIn("<script>", out)
        self.assertIn("<strong>b</strong>", out)
        self.assertIn("<em>i</em>", out)
        self.assertIn('href="https://e.com"', out)

    def test_double_bars_hide_a_spoiler(self):
        """Killed ||Vaas|| hides the name; unpaired bars stay plain."""
        out = richtext.render("Killed ||Vaas||. Then ||open")
        self.assertIn('class="ml-spoiler"', out)
        self.assertIn(">Vaas</span>", out)
        self.assertIn("||open", out)

    def test_javascript_links_are_not_links(self):
        """Only http and https links are turned into anchors."""
        self.assertNotIn("<a ", richtext.render("[x](javascript:alert(1))"))

    def test_quote(self):
        """A block starting with a greater-than sign becomes a quote."""
        self.assertIn("<blockquote", richtext.render("> said so"))


class PageTests(TestCase):
    """The new shell pages load and show the right things."""

    def setUp(self):
        """Create and log in a user."""
        self.user = get_user_model().objects.create_user("u", password="x")  # noqa: S106
        self.user.nav_prefs = {"_empty": "show"}
        self.user.save()
        self.client.force_login(self.user)

    def test_sidebar_groups(self):
        """The sidebar has categories with sub-items and no stray settings pages."""
        page = self.client.get(reverse("ml_franchises")).content.decode()
        for label in (
            "Watch",
            "Play",
            "Visual books",
            "Reading",
            "Listen",
            "Sports",
            "Events",
            "Collection",
        ):
            self.assertIn(f">{label}<", page)
        for sub in ("Diary", "Videos", "Matches", "Franchises", "Friends and plans"):
            self.assertIn(sub, page)
        self.assertNotIn("Browse comics and books", page)
        for sub in ("Anime Shows", "Anime Movies", "Anime Seasons", "TV Seasons"):
            self.assertIn(sub, page)
        self.assertNotIn("Anime Specials", page)

    def test_my_pages_use_the_main_shell(self):
        """Friends, events and library are not settings pages any more."""
        for name in ("ml_social", "ml_events", "ml_library", "ml_diary", "ml_videos"):
            page = self.client.get(reverse(name)).content.decode()
            self.assertIn("Watch", page, name)
            self.assertNotIn("Import Data", page, name)

    def test_diary_reviews_first(self):
        """Reviews lead; a spoiler review is folded; HTML is escaped."""
        work = Work.objects.create(kind=Kind.MOVIE, title="Heat")
        Opinion.objects.create(
            user=self.user,
            work=work,
            rating=4.5,
            review_md="**Great** <b>x</b>",
            spoiler=True,
        )
        page = self.client.get(reverse("ml_diary")).content.decode()
        self.assertIn("Contains spoilers", page)
        self.assertIn("<strong>Great</strong>", page)
        self.assertNotIn("<b>x</b>", page)

    def test_comments_show_in_place_and_post_back(self):
        """Diary shows the thread and form; posting returns to the diary."""
        work = Work.objects.create(kind=Kind.MOVIE, title="Heat")
        Opinion.objects.create(user=self.user, work=work, review_md="Good")
        self.client.post(
            reverse("ml_comments", args=[work.id]),
            {"body": "second thoughts", "next": reverse("ml_diary")},
        )
        page = self.client.get(reverse("ml_diary")).content.decode()
        self.assertIn("second thoughts", page)
        reply = self.client.post(
            reverse("ml_comments", args=[work.id]),
            {"body": "x", "next": "https://evil.example/"},
        )
        self.assertEqual(reply["Location"], reverse("ml_comments", args=[work.id]))
        detail = self.client.get(reverse("ml_work", args=[work.id])).content.decode()
        self.assertIn("second thoughts", detail)

    def test_reviews_show_status_and_filter(self):
        """Each review carries the work's status; the chips filter by it."""
        a = Work.objects.create(kind=Kind.GAME, title="Far Cry 3")
        b = Work.objects.create(kind=Kind.GAME, title="Doom")
        for work, status in ((a, "In progress"), (b, "Completed")):
            Opinion.objects.create(user=self.user, work=work, review_md="x")
            Progress.objects.create(user=self.user, work=work, status=status)
        page = self.client.get(reverse("ml_diary")).content.decode()
        self.assertIn(">In progress</span>", page)
        only = self.client.get(
            reverse("ml_diary") + "?status=Completed"
        ).content.decode()
        self.assertIn("Doom", only)
        self.assertNotIn("Far Cry 3", only)

    def test_diary_tab_skips_unfinished(self):
        """A play with no end date is not a diary entry."""
        work = Work.objects.create(kind=Kind.GAME, title="Far Cry 3")
        Experience.objects.create(user=self.user, work=work)
        page = self.client.get(reverse("ml_diary") + "?tab=diary").content.decode()
        self.assertNotIn("Far Cry 3", page)

    def test_cover_falls_back_to_the_tracker_image(self):
        """A work with no image of its own shows its tracker row's picture."""
        from app.models import Item  # noqa: PLC0415

        item = Item.objects.create(
            media_id="9",
            source="comicvine",
            media_type="comic",
            title="Nana",
            image="https://img.example/nana.jpg",
        )
        work = Work.objects.create(kind=Kind.COMIC, title="Nana", item=item)
        page = self.client.get(reverse("ml_browse")).content.decode()
        self.assertEqual(work.cover, "https://img.example/nana.jpg")
        self.assertIn("https://img.example/nana.jpg", page)

    def test_diary_tab_groups_by_month(self):
        """The dated tab has a month header and the entry's stars."""
        work = Work.objects.create(kind=Kind.MOVIE, title="Heat")
        exp = Experience.objects.create(
            user=self.user, work=work, ended_at=timezone.now()
        )
        Opinion.objects.create(user=self.user, work=work, experience=exp, rating=3.5)
        page = self.client.get(reverse("ml_diary") + "?tab=diary").content.decode()
        self.assertIn(timezone.now().strftime("%B %Y"), page)
        self.assertIn("Heat", page)

    def test_journal_has_music(self):
        """Listens show up in the journal as a daily summary."""
        now = timezone.now()
        for i in range(3):
            Listen.objects.create(
                user=self.user,
                listened_at=now - timedelta(minutes=i),
                artist="Burial",
                track=f"T{i}",
                release="Untrue",
                name_key=f"k{i}",
            )
        page = self.client.get(reverse("journal")).content.decode()
        self.assertIn("Listened to 3 tracks", page)
        self.assertIn("Burial", page)

    def test_empty_saved_filter_falls_back_to_all(self):
        """A saved status with no rows must not hide the whole list."""
        from app.models import Game, Item  # noqa: PLC0415

        item = Item.objects.create(
            media_id="1", source="manual", media_type="game", title="G"
        )
        Game.objects.create(item=item, user=self.user, status="Completed")
        self.user.game_status = "Wishlist"
        self.user.save()
        url = reverse("medialist", kwargs={"username": "u", "media_type": "game"})
        page = self.client.get(url).content.decode()
        self.assertIn("Nothing is marked Wishlist", page)
        self.assertIn("G", page)
        self.user.refresh_from_db()
        self.assertEqual(self.user.game_status, "All")
