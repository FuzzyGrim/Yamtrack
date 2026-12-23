"""Every media type has every feature, and everything can be reached (P9, P10).

P9: what one media type has, all of them have, on the owner's and the public side.
P10: every field a user owns has a control somewhere, and every page is linked.
"""

import re
from html.parser import HTMLParser
from unittest import mock
from urllib.parse import urlsplit

import requests
from django.apps import apps
from django.conf import settings
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import Resolver404, get_resolver, resolve, reverse
from django.utils import timezone
from simple_history.utils import bulk_create_with_history

from app import config, formatters
from app.forms import get_form_class
from app.management.commands.smoke import plain_paths, title_paths
from app.models import Episode, Item, MediaTypes, Status
from listens import ingest
from listens.models import Take
from listens.models import Track as SongModel

OK = 200
# seasons and episodes are shown under their show
TYPES = [t for t in MediaTypes.values if t not in ("season", "episode")]


class Routes(TestCase):
    """No route is swallowed by an earlier one (the dead "+" on game cards)."""

    SAMPLE = {"int": "1", "media_type": "game", "source": "tmdb", "uuid": "0" * 32}

    def test_every_route_reaches_its_own_view(self):
        """Build an address from each route and resolve it again."""
        todo = [("", pattern) for pattern in get_resolver().url_patterns]
        while todo:
            prefix, pattern = todo.pop()
            route = prefix + str(pattern.pattern)
            if hasattr(pattern, "url_patterns"):
                todo += [(route, child) for child in pattern.url_patterns]
                continue
            if route.startswith(("^", "admin")) or "(?P" in route:
                continue
            path = "/" + re.sub(
                r"<(?:(\w+):)?\w+>",
                lambda m: self.SAMPLE.get(m.group(1), "abc"),
                route,
            )
            with self.subTest(route=route):
                try:
                    match = resolve(path)
                except Resolver404:
                    continue  # a converter refused the sample
                self.assertEqual(match.route, route)


class Popups(TestCase):
    """Popups and menus start closed."""

    def test_what_starts_closed_is_cloaked(self):
        """Without x-cloak a closed popup or menu flashes while the page loads."""
        # one whole start tag, template tags and quoted ">" included
        tag = re.compile(
            r"""<[a-zA-Z](?:{%(?:[^%]|%(?!}))*%}|{{(?:[^}]|}(?!}))*}}"""
            r"""|{(?![%{])|"[^"]*"|'[^']*'|[^<>"'{])*>"""
        )
        closed = re.compile(
            r'x-show="(\w+(Open|Modal|Popup)|open|isClamped|show\w+Password)"'
        )
        bare = [
            f"{path.relative_to(settings.BASE_DIR)}: {found.group()[:80]}"
            for path in settings.BASE_DIR.rglob("*.html")
            for found in tag.finditer(path.read_text())
            if closed.search(found.group()) and "x-cloak" not in found.group()
        ]
        self.assertEqual(bare, [])


class Page(HTMLParser):
    """Collect the controls and local links of one page."""

    def __init__(self, html):
        """Read the whole page."""
        super().__init__()
        self.controls, self.links, self.fragments = [], set(), set()
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        """Note inputs by name and every address the page can open."""
        attrs = dict(attrs)
        if tag in ("input", "select", "textarea", "button") and attrs.get("name"):
            self.controls.append(attrs)
        for key in ("href", "action", "hx-get", "hx-post"):
            url = urlsplit(attrs.get(key) or "")
            if url.path.startswith("/") and not url.netloc:
                self.links.add(url.path)
                if key == "hx-get":
                    self.fragments.add(attrs[key])


class Library(TestCase):
    """One owner with a finished and a running title of every type."""

    @classmethod
    def setUpTestData(cls):
        """Track two titles of each type, scored 7 out of 10."""
        cls.user = get_user_model().objects.create_superuser(
            "u",
            password="p",  # noqa: S106
        )
        cls.user.profile_private = False
        cls.user.save(update_fields=["profile_private"])
        cls.media = {}
        for kind in TYPES:
            for status in (Status.COMPLETED.value, Status.IN_PROGRESS.value):
                cls.media[kind, status] = cls.track(kind, status)
        # a finished show counts its watched episodes
        watched = cls.track(
            "season",
            Status.COMPLETED.value,
            related_tv=cls.media["tv", Status.COMPLETED.value],
            season_number=1,
        )
        cls.episode(watched, "Seen")
        show = cls.media["tv", Status.IN_PROGRESS.value]
        season = cls.track(
            "season", Status.IN_PROGRESS.value, related_tv=show, season_number=1
        )
        cls.media["season", Status.IN_PROGRESS.value] = season
        cls.episode(season, "Ep")

    @classmethod
    def episode(cls, season, title):
        """Watch one scored episode of a season just now."""
        item = cls.item(
            "episode", title, season.item.media_id, season_number=1, episode_number=1
        )
        bulk_create_with_history(
            [
                Episode(
                    item=item, related_season=season, score=7, end_date=timezone.now()
                )
            ],
            Episode,
        )

    @staticmethod
    def item(kind, title, media_id, **extra):
        """Add a manual item."""
        return Item.objects.create(
            media_id=media_id,
            source="manual",
            media_type=kind,
            title=title,
            image=settings.IMG_NONE,
            **extra,
        )

    @classmethod
    def track(cls, kind, status, season_number=None, **extra):
        """Add one entry, finished just now when Completed."""
        # a season shares the id of its show
        media_id = f"{'tv' if season_number else kind}-{status}"
        item = cls.item(
            kind, f"Parity {kind} {status}", media_id, season_number=season_number
        )
        model = get_form_class(kind)._meta.model
        fields = {f.name for f in model._meta.get_fields()}
        values = {"score": 7, "notes": f"words on {kind}", "start_date": timezone.now()}
        if status == Status.COMPLETED.value:
            values["end_date"] = timezone.now()
        values = {k: v for k, v in values.items() if k in fields}
        media = model(user=cls.user, item=item, status=status, **values, **extra)
        return bulk_create_with_history([media], model, default_user=cls.user)[0]

    def setUp(self):
        """Log in and cut the network."""
        self.client.force_login(self.user)
        offline = mock.patch.object(
            requests.sessions.Session,
            "request",
            side_effect=requests.exceptions.ConnectionError("offline"),
        )
        offline.start()
        self.addCleanup(offline.stop)

    def read(self, url, data=None):
        """Return the body of a page that must load."""
        response = self.client.get(url, data or {})
        self.assertEqual(response.status_code, 200, url)
        return response


class MediaTypeParity(Library):
    """P9."""

    def whole_feed(self):
        """Return every page of the activity feed."""
        url, pages = reverse("journal"), []
        response = self.read(url)
        pages.append(response.content.decode())
        while response.context["has_next"]:
            response = self.read(f"{url}?{response.context['next_query']}")
            pages.append(response.content.decode())
        return "".join(pages)

    def test_every_type_is_on_every_surface(self):
        """Lists, home, statistics, journals and the public pages."""
        statistics = self.read(reverse("statistics")).context["media_count"]
        journal = self.read(reverse("journal_overview")).context
        public = self.read("/u/u/journal").context
        home = self.read("/").content.decode()
        feed = self.whole_feed()
        visitor = self.read("/u/u/").content.decode()
        finished = {
            name: {r["type"] for r in page["by_medium"] if r["completed"]}
            for name, page in (("journal", journal), ("public", public))
        }
        rated = {kind for kind, _rows in journal["top_rated"]}
        for kind in TYPES:
            done = f"Parity {kind} {Status.COMPLETED.value}"
            running = f"Parity {kind} {Status.IN_PROGRESS.value}"
            for layout in ("grid", "table"):
                with self.subTest(kind=kind, surface=f"list {layout}"):
                    url = reverse("medialist", args=["u", kind])
                    page = self.read(url, {"layout": layout}).content.decode()
                    self.assertIn(done, page)
            surfaces = {
                # manga and comics are the "Visual books" shelves
                "sidebar": (
                    reverse("ml_visual", args=[f"{kind}s" if kind == "comic" else kind])
                    if kind in ("manga", "comic")
                    else reverse("medialist", args=["u", kind])
                )
                in home,
                # a TV show is in progress through its season
                "home": kind == "tv" or running in home,
                "statistics": statistics.get(kind),
                "journal finished": kind in finished["journal"],
                "journal highest rated": kind in rated,
                "journal feed": done in feed or running in feed,
                "public home": done in visitor or running in visitor,
                "public journal finished": kind in finished["public"],
            }
            for surface, present in surfaces.items():
                with self.subTest(kind=kind, surface=surface):
                    self.assertTrue(present)

    def test_every_score_is_asked_on_the_users_scale(self):
        """A 0 to 100 user is never offered 0 to 10, whatever the type."""
        self.user.rating_scale = "100"
        self.user.save(update_fields=["rating_scale"])
        season = self.media["season", Status.IN_PROGRESS.value].item
        urls = [
            reverse("track_modal", args=["manual", kind, f"{kind}-{status}"])
            for kind, status in self.media
            if kind != "season"
        ]
        self.assertGreater(len(urls), len(TYPES))
        urls.append(
            reverse("track_modal", args=["manual", "season", season.media_id, 1])
        )
        urls.append(reverse("season_details", args=["manual", season.media_id, "x", 1]))
        anime = self.media["anime", Status.COMPLETED.value].item
        urls.append(reverse("anime_episodes", args=[anime.pk]))
        for url in urls:
            with self.subTest(url=url):
                page = Page(self.read(url).content.decode())
                asked = [c for c in page.controls if c["name"] == "score"]
                self.assertEqual({c.get("max") for c in asked} - {"100"}, set())

    def test_music_is_beside_the_other_media(self):
        """Songs are in both journals and on the public side, rated like the rest."""
        ingest.record(self.user, "t", "1", timezone.now(), "Parity band", "Song")
        song = SongModel.objects.get(user=self.user)
        Take.objects.create(user=self.user, track=song, rating=7)
        self.user.rating_scale = "100"
        self.user.save(update_fields=["rating_scale"])
        for url in (reverse("journal_overview"), "/u/u/journal", "/u/u/", "/u/u/music"):
            with self.subTest(url=url):
                self.assertContains(self.read(url), "Parity band")
        page = Page(
            self.read(reverse("ml_track_page", args=["u", song.pk])).content.decode()
        )
        typed = [c for c in page.controls if c["name"] == "rating"]
        self.assertEqual(
            {(c["value"], c["placeholder"]) for c in typed},
            {("70", formatters.typed_hint("100"))},
        )

    def test_every_status_has_one_colour_that_exists(self):
        """Text, background, button and chart colour of a status are one hue."""
        css = "".join(
            (settings.BASE_DIR / "static/css" / name).read_text()
            for name in ("main.css", "medialedger.css", "themes.css", "tokens.css")
        )
        hues = {c["hex"]: name for name, c in config.COLORS.items()}
        for status in Status.values:
            with self.subTest(status=status):
                look = config.STATUS_CONFIG[status]
                hue = hues[look["stats_color"]]
                for key in (
                    "text_color",
                    "background_color",
                    "background_color_strong",
                    "button_color",
                ):
                    for name in look[key].split():
                        self.assertIn(f"-{hue}-", name)
                        selector = name.replace(":", r"\:").replace("/", r"\/")
                        self.assertIn(f".{selector}", css, f"{key}: no such class")


class Reachable(Library):
    """P10."""

    def crawl(self):
        """Read every page and every piece a page loads."""
        queue = [*plain_paths(), *title_paths(self.user)]
        queue += [
            reverse("public_title", args=["u", m.item_id]) for m in self.media.values()
        ]
        queue += [f"/u/u/{p}" for p in ("", "library", "journal")]
        queue += [reverse("medialist", args=["u", kind]) for kind in TYPES]
        pages = {}
        while queue:
            url = queue.pop()
            if url in pages or "logout" in url:
                continue
            response = self.client.get(url)
            kind = response.headers.get("Content-Type", "")
            if response.status_code != OK or not kind.startswith("text/html"):
                continue
            pages[url] = Page(response.content.decode())
            queue += pages[url].fragments
        return pages

    def test_every_field_a_user_owns_has_a_control(self):
        """What the database keeps about a user's choice can be chosen."""
        pages = self.crawl().values()
        controls = [c for page in pages for c in page.controls]
        names = {c["name"] for c in controls}
        libraries = {
            c.get("value") for c in controls if c["name"] == "media_types_checkboxes"
        }
        links = {link for page in pages for link in page.links}

        # set by a link or an upload rather than a named control
        by_address = {
            "token": "/regenerate_token",
            "parent": "/settings/accounts/",
            "avatar": "/settings/avatar",
            "nav_prefs": "/settings/sidebar",
            "hidden": "/hide",
            "home_hide_unreleased": "/",
        }
        # the control's name, where it is not the field's
        sent_as = {
            "commentary_view": "mode",
            "public_off": "show",
            "public_os_filter": "os",
            "goals": "goal_movie",
            # only types with a second source offer a choice
            "default_sources": "source_book",
            "hidden_statuses": "hide_movie",
            "offered_statuses": "offer_movie",
            "notification_excluded_items": "q",
        }
        # the app's own bookkeeping, or Django's account fields
        internal = {
            "id", "item", "user", "created_at", "progressed_at", "related_tv",
            "password", "last_login", "is_superuser", "groups", "user_permissions",
            "first_name", "last_name", "email", "is_staff", "is_active",
            "date_joined", "is_demo", "last_search_type",
        }  # fmt: skip
        # a list remembers what you last picked in its menu, sent as these
        remembered = {"_layout": "layout", "_sort": "sort", "_status": "status"}
        models = [apps.get_model("app", t) for t in [*TYPES, "season"]]
        models.append(get_user_model())
        for model in models:
            for field in [*model._meta.fields, *model._meta.many_to_many]:
                name = sent_as.get(field.name, field.name)
                if name in internal:
                    continue
                for ending, sent in remembered.items():
                    if name.endswith(ending):
                        name = sent
                with self.subTest(model=model.__name__, field=field.name):
                    if name in by_address:
                        self.assertTrue(any(by_address[name] in u for u in links))
                    elif name.endswith("_enabled") and name[:-8] in MediaTypes.values:
                        # seasons are switched with their show
                        kind = "tv" if name == "season_enabled" else name[:-8]
                        self.assertIn(kind, libraries)
                    else:
                        self.assertIn(name, names)

    def test_every_page_is_linked_from_another(self):
        """A page only its address can open is a page nobody finds."""
        pages = self.crawl()
        linked = {
            link for url, page in pages.items() for link in page.links if link != url
        }
        for path in sorted(set(plain_paths())):
            if path in pages:
                with self.subTest(path=path):
                    self.assertIn(path, linked)
