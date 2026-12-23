"""Create events (idempotent when a source id is given) and log attendance."""

from datetime import timedelta
from decimal import Decimal, InvalidOperation

from django.utils import timezone

from events.notifications import send_user_notification
from sports.models import Attendance, Event, Follow

MAX_RATING = 5


def add_event(*, source="manual", source_ref="", **fields):
    """Create an event, or return the existing one for the same source id."""
    if source_ref:
        event, _ = Event.objects.get_or_create(
            source=source, source_ref=source_ref, defaults=fields
        )
        return event
    return Event.objects.create(source=source, **fields)


def attend(user, event, status, rating=None, note="", moments="", *, classic=False):
    """Set my status (and optional rating, 0.5 to 5) for an event."""
    if status not in Attendance.Status.values:
        msg = f"Unknown status: {status}"
        raise ValueError(msg)
    if rating not in (None, ""):
        try:
            rating = Decimal(str(rating))
        except InvalidOperation as e:
            msg = "Bad rating"
            raise ValueError(msg) from e
        if not Decimal("0.5") <= rating <= MAX_RATING or rating * 2 % 1:
            msg = "Rating must be 0.5 to 5 in half steps"
            raise ValueError(msg)
    else:
        rating = None
    row, _ = Attendance.objects.update_or_create(
        user=user,
        event=event,
        defaults={
            "status": status,
            "rating": rating,
            "note": note,
            "moments": moments,
            "classic": classic,
        },
    )
    return row


def followed_events(user):
    """Events from followed competitions and teams, plus the ones I logged."""
    follows = Follow.objects.filter(user=user)
    comps = {f.name.casefold() for f in follows if f.kind == Follow.Kind.COMPETITION}
    teams = {f.name.casefold() for f in follows if f.kind == Follow.Kind.TEAM}
    logged = set(
        Attendance.objects.filter(user=user).values_list("event_id", flat=True)
    )
    # ponytail: filters in Python over every event; index when there are many
    return [
        e
        for e in Event.objects.all()
        if e.id in logged
        or e.competition.casefold() in comps
        or teams.intersection(str(p).casefold() for p in e.participants)
    ]


def of_sport(user, events, sport):
    """Narrow events to one sport: by its own field, else by a follow of that sport."""
    wanted = sport.casefold()
    follows = [
        f for f in Follow.objects.filter(user=user) if f.sport.casefold() == wanted
    ]
    comps = {f.name.casefold() for f in follows if f.kind == Follow.Kind.COMPETITION}
    teams = {f.name.casefold() for f in follows if f.kind == Follow.Kind.TEAM}
    return [
        e
        for e in events
        if e.sport.casefold() == wanted
        or (
            not e.sport
            and (
                e.competition.casefold() in comps
                or teams.intersection(str(p).casefold() for p in e.participants)
            )
        )
    ]


def send_fixture_alerts(users, now=None):
    """Push the followed fixtures of the next 24 hours, without scores."""
    now = now or timezone.now()
    until = now + timedelta(hours=24)
    sent = 0
    for user in users:
        urls = [u.strip() for u in user.notification_urls.splitlines() if u.strip()]
        rows = [e for e in followed_events(user) if now <= e.starts_at < until]
        if not urls or not rows:
            continue
        body = "\n".join(
            f"{timezone.localtime(e.starts_at):%Y-%m-%d %H:%M}  {e.title}"
            for e in sorted(rows, key=lambda e: e.starts_at)
        )
        send_user_notification(user, urls, "MediaLedger: fixtures", body)
        sent += 1
    return sent
