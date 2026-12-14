"""Create events (idempotent when a source id is given) and log attendance."""

from decimal import Decimal, InvalidOperation

from sports.models import Attendance, Event

MAX_RATING = 5


def add_event(*, source="manual", source_ref="", **fields):
    """Create an event, or return the existing one for the same source id."""
    if source_ref:
        event, _ = Event.objects.get_or_create(
            source=source, source_ref=source_ref, defaults=fields
        )
        return event
    return Event.objects.create(source=source, **fields)


def attend(user, event, status, rating=None, note=""):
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
        defaults={"status": status, "rating": rating, "note": note},
    )
    return row
