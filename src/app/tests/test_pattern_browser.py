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
from playwright.sync_api import TimeoutError as ClickTimeout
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


# number what can be clicked, and name it so each distinct control is tried once
CONTROLS = r"""() => {
  const what = 'button, summary, [role=button], a[href="#"], [\\@click], ' +
    '[x-on\\:click], [hx-get], [hx-post]';
  return [...document.querySelectorAll(what)].filter(e => {
    const trigger = e.getAttribute('hx-trigger');
    // checkVisibility also knows that a closed <details> hides what is inside
    return e.getClientRects().length && e.checkVisibility({visibilityProperty: true}) &&
      !e.disabled && !(e.type === 'submit' && e.form) &&
      !['BODY', 'FORM', 'INPUT', 'SELECT', 'TEXTAREA'].includes(e.tagName) &&
      !(trigger && !trigger.includes('click'));
  }).map((e, n) => {
    e.dataset.mlc = n;
    let name = e.getAttribute('aria-label') || e.title || e.textContent.trim();
    if (/extraordinarily|Donaudampf/.test(name)) name = 'a title';
    const does = e.getAttribute('@click') || e.getAttribute('x-on:click') ||
      e.getAttribute('hx-get') || e.getAttribute('hx-post') || '';
    return [n, [e.tagName, name.slice(0, 40), does.slice(0, 60)]
      .join('|').replace(/\d+/g, '#')];
  });
}"""

VALUES = """() => [...document.querySelectorAll('input, select, textarea')]
  .map(f => f.value + f.checked).join()"""

# an empty date gives "clear this date" nothing to do
DATES = """() => document.querySelectorAll(
  'input[type=date], input[type=datetime-local]')
  .forEach(f => f.value ||= f.type === 'date' ? '2020-01-02' : '2020-01-02T03:04')"""

# the choice already in force, such as the open tab: clicking it rightly does nothing
CURRENT = """e => /^\\w+ = [^!]+$/.test(e.getAttribute('@click') || '') &&
  /(^| )(on|(bg|border)-indigo\\S*)( |$)/.test(e.className)"""

WATCH = """() => {
  window.__changed = false;
  new MutationObserver(() => window.__changed = true).observe(document.documentElement,
    {subtree: true, childList: true, attributes: true, characterData: true});
}"""

# fields that arrive filled in must be values the browser accepts
FILLED = """() => [...document.forms].filter(f => f.getClientRects().length)
  .flatMap(f => [...f.elements])
  .filter(f => f.willValidate && f.value && !f.validity.valid)
  .map(f => 'refused ' + f.name + '=' + f.value + ' (' + f.validationMessage + ')')"""


# the edit column sits close beside a card's text, never over it
COLUMN = """() => {
  const found = [], range = document.createRange();
  for (const card of document.querySelectorAll('article.group')) {
    const text = card.querySelector(':scope > div:has(.ml-actions)');
    const icons = [...card.querySelectorAll('.ml-actions svg')]
      .map(i => i.getBoundingClientRect()).filter(r => r.width);
    if (!text || !icons.length) continue;
    const gap = Math.min(...icons.map(r => r.left)) - text.getBoundingClientRect().right
      + parseFloat(getComputedStyle(text).paddingRight);
    if (gap > 9) found.push('card wastes ' + Math.round(gap) + 'px beside its buttons');
    const walk = document.createTreeWalker(text, NodeFilter.SHOW_TEXT);
    for (let node; (node = walk.nextNode());) {
      if (node.parentElement.closest('.ml-actions') || !node.data.trim()) continue;
      range.selectNodeContents(node);
      const clip = node.parentElement.getBoundingClientRect();
      if ([...range.getClientRects()].some(t => icons.some(i =>
          Math.min(t.right, clip.right) > i.left + 1 && t.left < i.right - 1 &&
          t.bottom > i.top + 1 && t.top < i.bottom - 1)))
        found.push('text under a button: ' + node.data.trim().slice(0, 30));
    }
  }
  // known failure patterns (Handoff/ui-bugs-*.md), the ones a machine can see
  const shown = e => e.getClientRects().length &&
    e.checkVisibility({visibilityProperty: true});
  const ids = [...document.querySelectorAll('[id]')].map(e => e.id);
  const twice = ids.find((id, i) => ids.indexOf(id) !== i);
  if (twice) found.push('two elements share the id ' + twice);
  const fields = innerWidth < 640 ? 'input,select,textarea' : 'none';
  for (const e of document.querySelectorAll(fields)) {
    if (shown(e) && !['checkbox', 'radio', 'range', 'file', 'color'].includes(e.type) &&
        parseFloat(getComputedStyle(e).fontSize) < 16) {
      found.push('iOS zooms into ' + (e.name || e.type));
    }
  }
  const buttons = 'button:not(:disabled),[role=button],summary';
  for (const e of document.querySelectorAll(buttons)) {
    if (shown(e) && getComputedStyle(e).cursor === 'default') {
      found.push('button looks unclickable: ' + e.textContent.trim().slice(0, 20));
    }
  }
  const controls = 'input:not([type=hidden]),select,textarea,button,a[href]';
  for (const e of document.querySelectorAll(controls)) {
    if (!shown(e)) continue;
    const labels = [...(e.labels || [])].map(l => l.textContent.trim()).join('');
    const name = e.getAttribute('aria-label') || e.title || e.textContent.trim() ||
      e.value || e.getAttribute('placeholder') || labels ||
      e.querySelector('img[alt]:not([alt=""])');
    if (!name) found.push('control with no name: ' + e.outerHTML.slice(0, 90));
  }
  // a popup inside a faded, moved or container element opens under or inside it
  for (const veil of document.querySelectorAll('.fixed.inset-0')) {
    for (let e = veil.parentElement; e && e !== document.body; e = e.parentElement) {
      const s = getComputedStyle(e);
      if (s.opacity < 1 || s.filter !== 'none' || s.containerType !== 'normal') {
        found.push('popup held back by ' + e.className.slice(0, 60));
      }
    }
  }
  for (const veil of document.querySelectorAll('.fixed.inset-0')) {
    if (!shown(veil) || !veil.firstElementChild) continue;
    const all = veil.getBoundingClientRect();
    const wide = Math.abs(all.width - document.documentElement.clientWidth);
    if (wide > 2 || Math.abs(all.height - innerHeight) > 2) {
      found.push('popup is trapped inside part of the page');
    }
  }
  for (const grid of document.querySelectorAll('.media-grid')) {
    const rows = {};
    for (const card of grid.querySelectorAll('article')) {
      const box = card.getBoundingClientRect();
      if (box.height) (rows[Math.round(box.top)] ||= []).push(box.height);
    }
    const uneven = Object.values(rows).some(h => Math.max(...h) - Math.min(...h) > 1);
    if (uneven) found.push('cards in one row differ in height');
  }
  return found.slice(0, 3);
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
        column = self.page.evaluate(COLUMN)
        found = [*self.problems, *broken[:5], *sideways, *split, *column]
        self.problems.clear()
        return found

    def pages(self):
        """Return every address that answers with a page."""
        pages = []
        for path in sorted(set(self.paths())):
            response = self.client.get(path)
            kind = response.headers.get("Content-Type", "")
            if response.status_code == OK and kind.startswith("text/html"):
                pages.append(path)
        self.assertGreater(len(pages), 60)
        return pages

    def _open(self, path, steps):
        """Load the page, click the named controls in order, return what is there."""
        # a click may save a sort or filter, which would rename the next button
        get_user_model().objects.filter(pk=self.user.pk).update(**self.defaults)
        self.page.goto(self.live_server_url + path)
        self.page.wait_for_load_state("networkidle")
        for name in steps:
            found = {sig: n for n, sig in reversed(self.page.evaluate(CONTROLS))}
            if name not in found:
                return {}  # an earlier click changed the page
            self.page.locator(f"[data-mlc='{found[name]}']").click(timeout=3000)
            self.page.wait_for_timeout(200)
            self.page.wait_for_load_state("networkidle")
        return {sig: n for n, sig in reversed(self.page.evaluate(CONTROLS))}

    def test_a_script_error_reaches_the_server(self):
        """A button that fails in the browser still ends up in the problem report."""
        self.page.goto(self.live_server_url + "/settings/advanced")
        with self.page.expect_response("**/client-error") as answer:
            self.page.evaluate("setTimeout(() => { null.x })")
        self.problems.clear()

        self.assertEqual(answer.value.status, 204)

    def test_every_control_does_something(self):
        """P6: no dead button; what it opens is held to the same rules."""
        acted = []
        self.context.on("request", lambda r: acted.append(r.url))
        self.page.on("dialog", lambda d: (acted.append(d.type), d.dismiss()))
        for event in ("popup", "download", "filechooser"):
            self.page.on(event, lambda _e: acted.append("event"))
        self.context.add_init_script(
            "localStorage.clear(); sessionStorage.clear();"
            "window.print = () => { window.__changed = true };"
        )
        seen = set()
        # the style guide is a sheet of sample buttons that are meant to do nothing
        pages = [p for p in self.pages() if p != "/ml/components/"]
        only = os.environ.get("ML_PAGES")
        if only:
            pages = [p for p in pages if p in only.split()]
        self.defaults = get_user_model().objects.filter(pk=self.user.pk).values()[0]
        del self.defaults["id"], self.defaults["last_login"]
        for width in WIDTHS:
            self.page.set_viewport_size({"width": width, "height": 900})
            for path in pages:
                todo = [[name] for name in self._open(path, []) if name not in seen]
                seen.update(steps[0] for steps in todo)
                while todo:
                    steps = todo.pop()
                    with self.subTest(width=width, path=path, control=steps):
                        self._click_through(path, steps, acted, seen, todo)

    def _click_through(self, path, steps, acted, seen, todo):
        """Click the last of the steps and judge the result."""
        there = self._open(path, steps[:-1])
        if steps[-1] not in there:
            return  # an earlier click moved it away
        self.problems.clear()
        control = self.page.locator(f"[data-mlc='{there[steps[-1]]}']")
        html = control.evaluate("e => e.outerHTML.slice(0, 260)")
        self.page.evaluate(DATES)
        current = control.evaluate(CURRENT)
        values = self.page.evaluate(VALUES)
        box, view = control.bounding_box(), self.page.viewport_size
        # a backdrop is clicked beside whatever it sits behind
        backdrop = box and box["width"] >= view["width"]
        spot = {"x": box["width"] - 5, "y": box["height"] / 2} if backdrop else None
        self.page.evaluate(WATCH)
        url, requests_before = self.page.url, len(acted)
        try:
            control.click(timeout=3000, position=spot)
        except ClickTimeout as error:
            blocked = [s for s in str(error).splitlines() if "intercepts" in s]
            self.fail(f"cannot be clicked: {html} {blocked}")
        self.page.wait_for_timeout(300)
        # "add one" reloads the page, which must finish before it is read
        self.page.wait_for_load_state("load")
        self.page.wait_for_load_state("networkidle")
        # a request, a new address or any change to the page counts
        changed = (
            self.page.url != url
            or len(acted) > requests_before
            or self.page.evaluate("window.__changed !== false")
            or self.page.evaluate(VALUES) != values
        )
        self.assertTrue(changed or current, f"clicking did nothing: {html}")
        found = self.page.evaluate(FILLED) + self.problems_here()
        self.assertFalse(found, "\n".join(found))
        # one level down: only what this click revealed, not what now lies behind it
        if len(steps) == 1 and self.page.url == url:
            for _n, name in self.page.evaluate(CONTROLS):
                if name not in seen and name not in there:
                    seen.add(name)
                    todo.append([*steps, name])

    def test_every_page_at_both_widths(self):
        """P6, P7, P8."""
        pages = self.pages()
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
