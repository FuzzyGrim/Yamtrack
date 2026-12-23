"""Open every page against the data in this database and list the ones that crash."""

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.test import Client, override_settings
from django.urls import URLPattern, get_resolver, reverse

from app.models import BasicMedia, MediaTypes

# Addresses that sign out, leave the site, or are not pages.
SKIP = ("logout", "admin", "accounts/", "api/", "apis/", "oauth", "select2", "health")


def plain_paths(patterns=None, prefix=""):
    """Yield every address that needs no argument."""
    for entry in patterns if patterns is not None else get_resolver().url_patterns:
        route = prefix + str(entry.pattern)
        if "<" in route or "(" in route:
            continue
        if isinstance(entry, URLPattern):
            path = "/" + route.lstrip("^").rstrip("$\\Z")
            if not any(word in path for word in SKIP):
                yield path
        else:
            yield from plain_paths(entry.url_patterns, route)


def title_paths(user):
    """Yield the pages of every title the user tracks, and each library."""
    for kind in MediaTypes.values:
        if kind == MediaTypes.EPISODE.value:
            continue
        if kind != MediaTypes.SEASON.value:
            yield reverse("medialist", args=[user.username, kind])
        model = BasicMedia.objects.get_queryset().model._meta.apps.get_model(
            "app", kind
        )
        for media in model.objects.filter(user=user).select_related("item"):
            item = media.item
            if item.season_number is None:
                args = [item.source, kind, item.media_id]
                yield reverse("media_details", args=[*args, "x"])
                yield reverse("track_modal", args=args)
                yield reverse("history_modal", args=args)
            else:
                number = item.season_number
                yield reverse(
                    "season_details",
                    args=[item.source, item.media_id, "x", number],
                )


class Command(BaseCommand):
    """Read every page as one user and report server errors."""

    help = __doc__

    def add_arguments(self, parser):
        """Take the user to read as."""
        parser.add_argument("username")

    def handle(self, *_args, username, **_options):
        """Open each page; exit with an error when any of them crashes."""
        user = get_user_model().objects.filter(username=username).first()
        if user is None:
            msg = f"No user {username}"
            raise CommandError(msg)
        paths = sorted({*plain_paths(), *title_paths(user)})
        broken = []
        with override_settings(ALLOWED_HOSTS=["*"]):
            client = Client(raise_request_exception=False)
            client.force_login(user)
            for path in paths:
                status = client.get(path).status_code
                if status >= 500:  # noqa: PLR2004
                    broken.append(f"{status} {path}")
                    self.stdout.write(broken[-1])
        self.stdout.write(f"{len(paths)} pages read, {len(broken)} failed")
        if broken:
            msg = "Some pages crash"
            raise CommandError(msg)
