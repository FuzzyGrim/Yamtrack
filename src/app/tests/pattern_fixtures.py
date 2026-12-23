"""Shared helpers for the test_pattern_*.py files: no network, one user, any type."""

import re
from collections import Counter
from contextlib import contextmanager
from html.parser import HTMLParser
from unittest import mock
from urllib.parse import urljoin, urlsplit

import requests
from django.apps import apps
from django.db import transaction
from django.urls import Resolver404, resolve
from simple_history.utils import bulk_create_with_history

from app.models import Item, MediaTypes

IMG = "https://example.invalid/i.jpg"
TYPES = [t for t in MediaTypes.values if t not in ("season", "episode")]


def offline(case):
    """Make every outgoing request of this test fail."""
    patcher = mock.patch.object(
        requests.sessions.Session,
        "request",
        side_effect=requests.exceptions.ConnectionError("offline"),
    )
    patcher.start()
    case.addCleanup(patcher.stop)


@contextmanager
def rolled_back(case, **labels):
    """Run one case as a subTest and throw its rows away."""
    with case.subTest(**labels), transaction.atomic():
        try:
            yield
        finally:
            transaction.set_rollback(True)


def model(kind):
    """Return the model of a media type."""
    return apps.get_model("app", kind)


def item(kind, media_id="1", source="manual", title="", **numbers):
    """Get or make one item."""
    return Item.objects.get_or_create(
        media_id=media_id,
        source=source,
        media_type=kind,
        season_number=numbers.get("season"),
        episode_number=numbers.get("episode"),
        defaults={"title": title or f"My {kind}", "image": IMG},
    )[0]


def entry(user, kind, media_id="1", source="manual", title="", **fields):
    """Track a title without the side effects of save(), so any state can exist."""
    if kind == "season":
        show = entry(user, "tv", media_id, source, title)
        it = item("season", media_id, source, title, season=1)
        fields["related_tv"] = show
    else:
        it = item(kind, media_id, source, title)
    media = model(kind)(user=user, item=it, **fields)
    return bulk_create_with_history([media], model(kind))[0]


EPISODES = [
    {"episode_number": n, "air_date": f"2020-01-0{n}", "still_path": None, "name": "E"}
    for n in (1, 2, 3)
]


def fake_metadata(media_type, media_id, source, season_numbers=None, _episode=None):
    """Stand in for every provider: a show of one season of three episodes."""
    title = f"Title {media_id}"
    season = {
        "title": title,
        "image": IMG,
        "season_title": "Season 1",
        "season_number": 1,
        "max_progress": len(EPISODES),
        "episodes": EPISODES,
        "details": {},
    }
    if media_type == "season":
        return {**season, "media_id": media_id, "source": source}
    data = {
        "media_id": media_id,
        "source": source,
        "media_type": media_type,
        "title": title,
        "image": IMG,
        "max_progress": 3 if media_type == "tv" else 24,
        "last_episode_season": 1,
        "details": {"seasons": 1, "platforms": []},
        "related": {
            "seasons": [
                {"season_number": 1, "first_air_date": "2020-01-01", "image": IMG}
            ]
        },
    }
    for number in season_numbers or []:
        data[f"season/{number}"] = {**season, "season_number": number}
    return data


def providers(case):
    """Answer every provider look-up with fake_metadata, and stay offline."""
    offline(case)
    tmdb = "app.providers.tmdb."
    for target, answer in (
        ("app.providers.services.get_media_metadata", fake_metadata),
        (f"{tmdb}movie", lambda i: fake_metadata("movie", i, "tmdb")),
        (f"{tmdb}tv_with_seasons", lambda i, s: fake_metadata("tv", i, "tmdb", s)),
        (f"{tmdb}find", lambda *_: {}),
        ("app.providers.mal.anime", lambda i: fake_metadata("anime", i, "mal")),
        ("app.models.Item.fetch_releases", lambda *_, **__: None),
    ):
        patcher = mock.patch(target, side_effect=answer)
        if target.endswith("fetch_releases"):
            patcher = mock.patch(target, answer)
        patcher.start()
        case.addCleanup(patcher.stop)


LINK = re.compile(r'(?:href|hx-get)="([^"#]+)')
SKIP = ("/static/", "/media/", "logout", "/admin", "/__debug__")


def crawl(case, seeds, user=None, per_view=4):
    """Open pages breadth first, following links; yield (url, view, response).

    Every seed is opened; other pages of one view stop after `per_view`.
    """
    seen, views, queue = set(), Counter(), list(seeds)
    while queue:
        url = queue.pop(0)
        path = urlsplit(url).path
        if url in seen or any(word in path for word in SKIP):
            continue
        seen.add(url)
        try:
            view = resolve(path).view_name
        except Resolver404:
            continue
        views[view] += 1
        if views[view] > per_view and url not in seeds:
            continue
        if user:
            case.client.force_login(user)
        with rolled_back(case, open=url):
            response = case.client.get(url)
        yield url, view, response
        if not response.streaming and "html" in response.get("Content-Type", ""):
            queue += [
                urljoin(url, link.replace("&amp;", "&"))
                for link in LINK.findall(response.content.decode())
                if link.startswith(("/", "?"))
            ]


class Forms(HTMLParser):
    """Collect each form of a page with the values a browser would submit."""

    def __init__(self, html):
        """Parse the page."""
        super().__init__()
        self.forms, self.form, self.select, self.textarea = [], None, None, None
        self.feed(html)

    def handle_starttag(self, tag, attrs):  # noqa: C901
        """Open a form or record one control."""
        a = dict(attrs)
        if tag == "form":
            self.form = {"attrs": a, "data": {}}
            self.forms.append(self.form)
        if self.form is None or "disabled" in a:
            return
        name, kind = a.get("name"), a.get("type", "text")
        if tag == "select":
            self.select = [name, "multiple" in a, None, []]
        elif tag == "option" and self.select:
            value = a.get("value") or ""
            if self.select[2] is None:
                self.select[2] = value
            if "selected" in a:
                self.select[3].append(value)
        elif tag == "textarea" and name:
            self.textarea = name
            self._add(name, "")
        elif tag == "input" and name:
            if kind in ("submit", "button", "file", "image", "reset"):
                return
            if kind in ("checkbox", "radio") and "checked" not in a:
                return
            default = "on" if kind in ("checkbox", "radio") else ""
            self._add(name, a.get("value", default) or default)

    def handle_data(self, data):
        """Read the text of a textarea."""
        if self.textarea:
            self.form["data"][self.textarea][-1] += data

    def handle_endtag(self, tag):
        """Close a form, select or textarea."""
        if tag == "form":
            self.form = None
        elif tag == "textarea" and self.textarea:
            value = self.form["data"][self.textarea][-1]
            self.form["data"][self.textarea][-1] = value.removeprefix("\n")
            self.textarea = None
        elif tag == "select" and self.select:
            name, multiple, first, chosen = self.select
            if name and (chosen or (not multiple and first is not None)):
                for value in chosen if multiple else [(chosen or [first])[-1]]:
                    self._add(name, value)
            self.select = None

    def _add(self, name, value):
        self.form["data"].setdefault(name, []).append(value)
