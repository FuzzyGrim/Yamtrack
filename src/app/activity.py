"""The one activity read model: Journal, work history and Home all read it."""

from datetime import datetime, time, timedelta

from django.utils import timezone

from app import history_processor
from app.models import MediaTypes, Status
from ledger import events_feed
from listens import journal as music_journal

HOME_DAYS = 30
HOME_SCAN = 200  # history rows read to find real activity among the edits
CONSUMED_EVENTS = ("Logged", "Watched together")


def _day_start(moment):
    """Return local midnight of the day a moment falls on."""
    day = timezone.localdate(moment)
    return timezone.make_aware(datetime.combine(day, time.min))


def feed(user, start=None, end=None, limit=20, cursor=None):
    """Return (entries, index rows, has_next) for one page, newest first.

    Listens are one entry per day. Page edges are snapped to whole days so a
    day's rollup appears on exactly one page.
    """
    rows, has_next = history_processor.get_journal_page(
        user, start, end, limit=limit, cursor=cursor
    )
    entries = history_processor.build_journal_entries(rows, user)
    upper = _day_start(cursor[0]) if cursor is not None else None
    lower = _day_start(rows[-1][0]) if has_next and rows else start
    entries += events_feed.entries(user, lower, upper)
    return music_journal.merge(entries, user, lower, upper), rows, has_next


def _consumed(entry, change):
    """Return whether a change means you watched, played or read something.

    Ratings, comments, date fixes, plans and imported totals are edits, not activity.
    A change without "old" belongs to a newly added entry.
    """
    field = change["field"]
    new = change.get("new")
    if entry["media_type"] == MediaTypes.EPISODE.value:
        return field == "end_date" and _about_then(entry, new)
    if field == "progress":
        return "old" in change and (new or 0) > (change["old"] or 0)
    if field == "status":
        # setting a status is bookkeeping unless it says when you did it
        return new in (Status.IN_PROGRESS.value, Status.COMPLETED.value) and any(
            _about_then(entry, c.get("new"))
            for c in entry["changes"]
            if c["field"] in ("start_date", "end_date")
        )
    if field in ("start_date", "end_date"):
        return _about_then(entry, new)
    return False


def _about_then(entry, when):
    """Tell whether a date is about the moment it was entered, not a backdate."""
    return bool(when) and abs(entry["date"] - when) <= timedelta(days=2)


def recent(user, limit=5):
    """Return what you actually watched, played, read or heard lately, for Home."""
    rows, _ = history_processor.get_journal_page(user, limit=HOME_SCAN)
    entries = []
    for entry in history_processor.build_journal_entries(rows, user):
        entry["changes"] = [c for c in entry["changes"] if _consumed(entry, c)]
        if entry["changes"]:
            entries.append(entry)
    since = _day_start(timezone.now() - timedelta(days=HOME_DAYS))
    entries += [
        e
        for e in events_feed.entries(user, since)
        if e["event"]["text"] in CONSUMED_EVENTS
    ]
    return music_journal.merge(entries, user, since)[:limit]


def work_history(user, medias, media_type):
    """Return the timeline of every tracked instance of one work."""
    total = len(medias)
    timeline = []
    for index, media in enumerate(medias, start=1):
        if history := media.history.all():
            timeline.extend(
                history_processor.process_history_entries(
                    history, media_type, total - index + 1, user
                )
            )
    return timeline
