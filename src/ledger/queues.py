"""Two to-do views: what to rip, and what is new in what you follow."""

from datetime import timedelta

from django.utils import timezone

from app.models import TV, Episode, MediaTypes, Status
from catalog.models import Kind, Work
from events.models import Event
from ledger.models import Progress
from ownership.models import Availability, Possession
from relations.models import FranchiseMembership

RIPPABLE = (Kind.MOVIE, Kind.SHOW, Kind.ALBUM)


def rip_queue(user):
    """Return works you own on a disc that are not on any server yet."""
    on_server = Availability.objects.filter(user=user).values("work_id")
    rows = (
        Possession.objects.filter(
            user=user, disposed_on__isnull=True, work__kind__in=RIPPABLE
        )
        .exclude(work_id__in=on_server)
        .select_related("work")
        .order_by("work__title")
    )
    return list(rows)


def catch_up(user, *, today=None):
    """Return unseen works released lately or soon in franchises you follow.

    The window and media kinds are the user's catch-up choices.
    """
    today = today or timezone.localdate()
    days_back, days_ahead = user.catch_up_days_back, user.catch_up_days_ahead
    followed = FranchiseMembership.objects.filter(work__progress__user=user).values(
        "franchise"
    )
    known = Progress.objects.filter(user=user).values("work_id")
    works = Work.objects.all()
    if user.catch_up_kinds:
        works = works.filter(kind__in=user.catch_up_kinds)
    return list(
        works.filter(
            franchises__franchise__in=followed,
            first_release_date__gte=today - timedelta(days=days_back),
            first_release_date__lte=today + timedelta(days=days_ahead),
        )
        .exclude(pk__in=known)
        .distinct()
        .order_by("first_release_date", "title")
    )


def new_episodes(user, *, today=None):
    """Return unwatched episodes aired lately or soon, of shows you track.

    One entry per season, in the same window as the franchise list.
    """
    if user.catch_up_kinds and Kind.SHOW not in user.catch_up_kinds:
        return []
    today = today or timezone.localdate()
    shows = set(
        TV.objects.filter(user=user)
        .exclude(status=Status.DROPPED.value)
        .values_list("item__source", "item__media_id")
    )
    watched = set(
        Episode.objects.filter(related_season__user=user).values_list(
            "item__source",
            "item__media_id",
            "item__season_number",
            "item__episode_number",
        )
    )
    events = (
        Event.objects.filter(
            item__media_type=MediaTypes.SEASON.value,
            item__media_id__in=[media_id for _, media_id in shows],
            content_number__isnull=False,
            datetime__date__gte=today - timedelta(days=user.catch_up_days_back),
            datetime__date__lte=today + timedelta(days=user.catch_up_days_ahead),
        )
        .select_related("item")
        .order_by("datetime", "content_number")
    )
    seasons = {}
    for event in events:
        item = event.item
        key = (item.source, item.media_id)
        if key not in shows:
            continue
        if (*key, item.season_number, event.content_number) in watched:
            continue
        row = seasons.setdefault(
            item.pk, {"item": item, "date": event.datetime, "episodes": []}
        )
        row["episodes"].append(event.content_number)
    return list(seasons.values())
