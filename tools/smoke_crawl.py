"""Follow every internal link as one user and report pages that fail.

Usage inside the app container: python smoke_crawl.py USERNAME
GET requests only. Exit status 1 when any page answers 500 or more.
"""

# ruff: noqa: T201, E402, PLR2004, INP001

import collections
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path.cwd()))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

import django

django.setup()

from django.contrib.auth import get_user_model
from django.test import Client
from django.urls import Resolver404, resolve

PER_VIEW = int(os.environ.get("PER_VIEW", "6"))
LINK = re.compile(r'(?:href|hx-get)="(/(?!/)[^"#]*)')
SKIP = re.compile(
    r"^/(static|media|accounts/logout|select2)|delete|remove|logout|/export|refresh|sync"
)


def main(username):
    """Crawl from the home page, at most PER_VIEW pages for each view."""
    client = Client(raise_request_exception=False, HTTP_HOST="localhost")
    client.force_login(get_user_model().objects.get(username=username))
    queue = collections.deque([("/", "start")])
    seen, per_view, bad, count = {"/"}, collections.Counter(), [], 0
    while queue:
        url, source = queue.popleft()
        response = client.get(url)
        count += 1
        if response.status_code >= 400:
            bad.append((response.status_code, url, source))
        if "text/html" not in response.get("Content-Type", "") or response.streaming:
            continue
        for raw in LINK.findall(response.content.decode(errors="replace")):
            link = raw.replace("&amp;", "&")
            if link in seen or SKIP.search(link):
                continue
            seen.add(link)
            try:
                view = resolve(link.split("?")[0]).view_name
            except Resolver404:
                view = "unresolved"
            key = (view, tuple(sorted(re.findall(r"[?&](\w+)=", link))))
            if per_view[key] < PER_VIEW:
                per_view[key] += 1
                queue.append((link, url))
    print(f"crawled {count} pages, {len(bad)} failed")
    for status, url, source in sorted(bad, reverse=True):
        print(status, url, "from", source)
    return int(any(status >= 500 for status, _, _ in bad))


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
