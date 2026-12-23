"""Browser sweep over every page with awkward data (patterns P1, P6, P7, P8).

P1: every status choice on every edit form passes the browser's own validation.
P6: no page logs a console error or has a failed request of its own.
P7: no page or card scrolls sideways and no ordinary word is broken in two, at
desktop or phone width.
P8: no image is without a source or fails to load.
"""

import base64
import os
import threading
from datetime import timedelta
from unittest import mock

import requests
from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.core.handlers.wsgi import WSGIHandler
from django.urls import reverse
from django.utils import timezone
from playwright.sync_api import sync_playwright
from simple_history.utils import bulk_create_with_history

from app import config
from app.forms import get_form_class
from app.management.commands.smoke import plain_paths, title_paths
from app.models import Episode, GameRecord, Item, MediaTypes
from catalog.models import Kind, Work
from ledger.models import Experience, Opinion
from listens import ingest
from listens.models import Artist, Release, Track
from lists.models import CustomList, CustomListItem

WIDTHS = (1400, 390)
OK, BAD_REQUEST = 200, 400
PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9"
    "awAAAABJRU5ErkJggg=="
)
LONG = "Donaudampfschifffahrtsgesellschaftskapitaensmuetze"
TITLE = f"An extraordinarily long title that goes on and on {LONG} and on"
NOTES = f"{'A long note. ' * 60}https://example.invalid/{'a' * 150}"
COVER = "https://covers.example.invalid/c.jpg"
BIG = 999_999

# fill lazy covers in, then wait for every image
IMAGES = """async () => {
  for (const i of document.images) {
    if (i.dataset.src) i.src = i.dataset.src;
    i.loading = 'eager';
  }
  await Promise.all([...document.images].map(
    i => i.complete ? 0 : new Promise(done => { i.onload = i.onerror = done; })));
  return [...document.images]
    .filter(i => i.getClientRects().length)
    .filter(i => !i.getAttribute('src') || !i.naturalWidth)
    .map(i => 'broken image ' + i.outerHTML.slice(0, 160));
}"""

# the page, anything with a sideways scrollbar, and cards whose content pokes out
OVERFLOW = """() => {
  const root = document.documentElement, found = [];
  const past = e => e.getBoundingClientRect().right > root.clientWidth + 1;
  if (root.scrollWidth > root.clientWidth + 1) {
    const culprits = [...document.body.querySelectorAll('*')]
      .filter(e => past(e) && ![...e.children].some(past)).slice(0, 2)
      .map(e => [e.tagName, e.getAttribute('class'),
        e.textContent.trim().slice(0, 30)].join(' '));
    found.push('page is ' + root.scrollWidth + ' wide in ' + root.clientWidth +
      ' past the edge: ' + culprits.join(' ; '));
  }
  for (const e of document.body.querySelectorAll('*')) {
    if (!e.clientWidth || e.scrollWidth <= e.clientWidth + 1) continue;
    // wide tables, tab strips and the year of activity squares are meant to scroll
    if (e.matches('.overflow-x-auto, .ml-scroll')) continue;
    if (e.querySelector(':scope > [x-ref=graphContainer]')) continue;
    const flow = getComputedStyle(e).overflowX;
    const card = flow === 'visible' && e.matches('[class*=rounded], [class*=card]');
    if (flow === 'auto' || flow === 'scroll' || card) {
      const edge = e.getBoundingClientRect().right;
      const out = [...e.querySelectorAll('*')].find(c =>
        c.getBoundingClientRect().right > edge + 1);
      found.push(`sideways ${e.tagName} "${e.className}" ` +
        `${e.scrollWidth}>${e.clientWidth} from ` +
        (out ? [out.tagName, out.getAttribute('class'),
          out.textContent.trim().slice(0, 40)].join(' ') : '?'));
    }
  }
  return found.slice(0, 5);
}"""

# an ordinary word broken across two lines ("Universa lis"); long ones may wrap
SPLIT = """() => {
  const found = [], range = document.createRange();
  const walk = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  for (let node; (node = walk.nextNode()) && found.length < 5;) {
    if (!node.parentElement.getClientRects().length) continue;
    for (const word of node.data.matchAll(/[A-Za-z]{2,16}(?![^\\s.,:])/g)) {
      const before = node.data[word.index - 1];
      if (before && !/\\s/.test(before)) continue;
      range.setStart(node, word.index);
      range.setEnd(node, word.index + word[0].length);
      const lines = new Set([...range.getClientRects()]
        .filter(r => r.width > 1).map(r => Math.round(r.top)));
      if (lines.size > 1)
        found.push('word split "' + word[0] + '" in ' + node.parentElement.tagName +
          ' "' + node.parentElement.className + '" ' + node.parentElement.clientWidth +
          'px wide');
    }
  }
  return found;
}"""

# try every status choice and name the fields the browser would refuse
VALIDITY = """form => {
  const refused = [];
  const check = choice => {
    if (form.checkValidity()) return;
    for (const f of form.elements)
      if (f.willValidate && !f.validity.valid)
        refused.push(`${choice}: ${f.name}=${f.value} (${f.validationMessage})`);
  };
  check('as opened');
  const select = form.querySelector('select[name=status]');
  for (const option of select ? [...select.options] : []) {
    select.value = option.value;
    select.dispatchEvent(new Event('change', {bubbles: true}));
    check(option.value);
  }
  return refused;
}"""


class BrowserSweep(StaticLiveServerTestCase):
    """One browser and one page over a library of worst cases."""

    @classmethod
    def setUpClass(cls):
        """Start the browser."""
        os.environ["DJANGO_ALLOW_ASYNC_UNSAFE"] = "true"
        super().setUpClass()
        cls.playwright = sync_playwright().start()
        cls.browser = cls.playwright.chromium.launch()
        cls.context = cls.browser.new_context(service_workers="block")
        cls.page = cls.context.new_page()
        cls.problems = []
        cls.context.route("**/*", cls._route)
        cls.page.on("console", cls._console)
        cls.page.on("pageerror", lambda e: cls.problems.append(f"script {e}"))
        cls.page.on("response", cls._response)

    @classmethod
    def tearDownClass(cls):
        """Stop the browser."""
        cls.browser.close()
        cls.playwright.stop()
        super().tearDownClass()

    @classmethod
    def _route(cls, route):
        """Keep the browser offline; a foreign image is a tiny real one."""
        if route.request.url.startswith(cls.live_server_url):
            route.continue_()
        elif route.request.resource_type == "image":
            route.fulfill(body=PNG, content_type="image/png")
        else:
            route.fulfill(body="", content_type="text/plain")

    @classmethod
    def _console(cls, message):
        if message.type == "error":
            url = message.location.get("url", "")
            cls.problems.append(f"console {message.text} {url}")

    @classmethod
    def _response(cls, response):
        if response.status >= BAD_REQUEST and response.url.startswith(
            cls.live_server_url
        ):
            cls.problems.append(f"{response.status} {response.url}")

    def setUp(self):
        """Seed every type in every status and log the browser in."""
        offline = mock.patch.object(
            requests.sessions.Session,
            "request",
            side_effect=requests.exceptions.ConnectionError("offline"),
        )
        offline.start()
        self.addCleanup(offline.stop)
        # the longest real country name, as TMDB would list it on the preferences page
        regions = mock.patch(
            "app.providers.tmdb.watch_provider_regions",
            return_value=[("GS", "South Georgia and the South Sandwich Islands")],
        )
        regions.start()
        self.addCleanup(regions.stop)
        # the server threads share one in-memory SQLite connection, which crashes
        # when a page's covers are read at the same moment
        lock, serve = threading.Lock(), WSGIHandler.__call__

        def one_at_a_time(handler, environ, start_response):
            with lock:
                return serve(handler, environ, start_response)

        serial = mock.patch.object(WSGIHandler, "__call__", one_at_a_time)
        serial.start()
        self.addCleanup(serial.stop)
        self.user = get_user_model().objects.create_superuser(
            "u",
            password="p",  # noqa: S106
        )
        self.user.profile_private = False
        self.user.save(update_fields=["profile_private"])
        self.entries = []
        self._seed()
        self.client.force_login(self.user)
        self.context.clear_cookies()
        self.context.add_cookies(
            [
                {
                    "name": settings.SESSION_COOKIE_NAME,
                    "value": self.client.cookies[settings.SESSION_COOKIE_NAME].value,
                    "url": self.live_server_url,
                }
            ]
        )

    def _item(self, kind, media_id, **extra):
        number = Item.objects.count()
        return Item.objects.create(
            media_id=media_id,
            source="manual",
            media_type=kind,
            title=f"{TITLE} {kind} {media_id}",
            image=COVER if number % 2 else settings.IMG_NONE,
            **extra,
        )

    def _track(self, item, status, **extra):
        """Add one entry without running save() side effects."""
        model = get_form_class(item.media_type)._meta.model
        fields = {f.name for f in model._meta.get_fields()}
        started = timezone.now() - timedelta(days=400, microseconds=123456)
        values = {
            "score": 10,
            "progress": BIG,
            "notes": NOTES,
            "start_date": started,
            "end_date": None,
        }
        if status == "Completed":
            values["end_date"] = started + timedelta(days=3, seconds=7)
        values = {k: v for k, v in values.items() if k in fields}
        # progress of a TV show or season is counted from its episodes
        if item.media_type in ("tv", "season"):
            values.pop("progress", None)
        media = model(user=self.user, item=item, status=status, **values, **extra)
        return bulk_create_with_history([media], model)[0]

    def _seed(self):
        kinds = [k for k in MediaTypes.values if k != MediaTypes.EPISODE.value]
        for kind in kinds:
            for n, (status, _label) in enumerate(config.statuses_for(kind)):
                media_id = f"{kind}{n}"
                extra = {}
                if kind == MediaTypes.SEASON.value:
                    show = self._item("tv", media_id)
                    extra["related_tv"] = self._track(show, "In progress")
                    item = self._item(kind, media_id, season_number=1)
                else:
                    item = self._item(kind, media_id)
                media = self._track(item, status, **extra)
                self.entries.append((item, media))
        season = next(m for i, m in self.entries if i.media_type == "season")
        for number in (1, 2):
            episode = self._item(
                "episode",
                season.item.media_id,
                season_number=1,
                episode_number=number,
            )
            bulk_create_with_history(
                [Episode(item=episode, related_season=season, notes=NOTES, score=10)],
                Episode,
            )
        self._seed_extras()

    def _seed_extras(self):
        items = {i.media_type: i for i, _media in self.entries}
        GameRecord.objects.create(
            user=self.user,
            item=items["game"],
            kind=GameRecord.Kind.ACCOUNT,
            title=TITLE,
            text=NOTES,
            fields=[[f"Field {LONG}", f"{BIG} {LONG}"] for _ in range(8)],
        )
        # ledger works: one borrows the tracker's picture, one has none at all
        works = [
            Work.objects.create(kind=Kind.GAME, title=TITLE, item=items["game"]),
            Work.objects.create(kind=Kind.MOVIE, title=TITLE),
        ]
        for work in works:
            seen = Experience.objects.create(
                user=self.user, work=work, ended_at=timezone.now()
            )
            Opinion.objects.create(
                user=self.user, work=work, experience=seen, review_md=NOTES, rating=5
            )
        self.work = works[0]
        for n in range(2):
            ingest.record(
                self.user,
                "test",
                str(n),
                timezone.now() - timedelta(hours=n),
                f"{LONG} artist {n}",
                f"{TITLE} song",
                release=f"{TITLE} album",
            )
        self.list = CustomList.objects.create(
            name=TITLE, description=NOTES, owner=self.user
        )
        for item, _media in self.entries[::6]:
            CustomListItem.objects.create(custom_list=self.list, item=item)

    def paths(self):
        """Yield every page with a fixed address and one of each with data."""
        yield from plain_paths()
        for path in title_paths(self.user):
            if "_modal/" not in path:
                yield path
        for kind in MediaTypes.values:
            if kind not in ("season", "episode"):
                for layout in ("grid", "table"):
                    yield reverse("medialist", args=["u", kind]) + f"?layout={layout}"
        for item, _media in self.entries[::6]:
            yield reverse("public_title", args=["u", item.pk])
        yield reverse("list_detail", args=[self.list.pk])
        yield reverse("ml_work", args=[self.work.pk])
        for name, model in (
            ("ml_artist_page", Artist),
            ("ml_album_page", Release),
            ("ml_track_page", Track),
        ):
            yield reverse(name, args=["u", model.objects.first().pk])
        yield "/u/music?q=" + LONG
        for page in ("", "library", "journal", "music"):
            yield f"/u/u/{page}"

    def problems_here(self):
        """Return what is wrong with the page as it stands now."""
        self.page.wait_for_load_state("networkidle")
        broken = self.page.evaluate(IMAGES)
        sideways = self.page.evaluate(OVERFLOW)
        split = self.page.evaluate(SPLIT)
        found = [*self.problems, *broken[:5], *sideways, *split]
        self.problems.clear()
        return found

    def test_every_page_at_both_widths(self):
        """P6, P7, P8."""
        pages = []
        for path in sorted(set(self.paths())):
            response = self.client.get(path)
            kind = response.headers.get("Content-Type", "")
            if response.status_code == OK and kind.startswith("text/html"):
                pages.append(path)
        self.assertGreater(len(pages), 60)
        for width in WIDTHS:
            self.page.set_viewport_size({"width": width, "height": 900})
            for path in pages:
                self.problems.clear()
                self.page.goto(self.live_server_url + path)
                found = self.problems_here()
                with self.subTest(width=width, path=path):
                    self.assertFalse(found, "\n".join(found))

    def test_every_edit_form_accepts_every_status(self):
        """P1 in the browser, with the open form held to P6 and P7 on a phone."""
        self.page.set_viewport_size({"width": 390, "height": 844})
        for item, media in self.entries:
            args = [item.source, item.media_type, item.media_id]
            path = reverse("media_details", args=[*args, "x"])
            if item.season_number is not None:
                path = reverse(
                    "season_details",
                    args=[item.source, item.media_id, "x", item.season_number],
                )
            with self.subTest(media_type=item.media_type, status=media.status):
                self.problems.clear()
                self.page.goto(self.live_server_url + path)
                self.page.locator(
                    f"""button[hx-get*="track_modal"][hx-vals*='"{media.pk}"']"""
                ).first.click()
                form = self.page.locator("form[hx-post*='media_save']:visible")
                form.wait_for()
                self.page.wait_for_load_state("networkidle")
                refused = form.evaluate(VALIDITY)
                found = refused + self.problems_here()
                self.assertFalse(found, "\n".join(found))

    def test_episode_forms_are_valid(self):
        """P1 for the episode forms of a season page."""
        item = Item.objects.filter(media_type="episode").first()
        self.page.goto(
            self.live_server_url
            + reverse("season_details", args=["manual", item.media_id, "x", 1])
        )
        forms = self.page.locator("form[hx-post*='episode_save']")
        self.assertGreater(forms.count(), 0)
        for n in range(forms.count()):
            with self.subTest(form=n):
                self.assertEqual(forms.nth(n).evaluate(VALIDITY), [])
