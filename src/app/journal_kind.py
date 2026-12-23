"""Tell real activity (watching, playing) from edits to a record in the Journal."""

from django.db.models import F, OuterRef, Q, Subquery
from django.db.models.functions import Coalesce

from app.models import MediaTypes, Status

ACTIVITY = "activity"
ADDED = "added"
EDIT = "edit"


def _number(value):
    """Return value as a number, 0 when it is empty or not numeric."""
    try:
        return float(value or 0)
    except (TypeError, ValueError):
        return 0.0


def classify(changes, created, media_type):
    """Return "activity", "added" or "edit" for one journal entry.

    activity: progress went up, or the status says someone is watching, playing,
    reading, finished, paused or stopped. added: put on a list, nothing done yet.
    edit: anything else, such as a score, note, date or a progress correction.
    """
    if media_type == MediaTypes.EPISODE.value:
        return ACTIVITY if created else EDIT
    added = created
    for change in changes:
        field, old, new = change.get("field"), change.get("old"), change.get("new")
        if field == "status":
            if new == Status.PLANNING.value:
                added = added or old is None
            else:
                return ACTIVITY
        elif field == "progress" and _number(new) > _number(old):
            return ACTIVITY
    return ADDED if added else EDIT


def activity_only(model, queryset):
    """Keep the history rows of a model that count as activity, for the heatmap.

    Mirrors classify(): a new row with a status other than planning, a status
    change to something other than planning, or progress that went up.
    """
    names = {f.name for f in model._meta.get_fields()}
    if media_is_episode(model):
        return queryset.filter(history_type="+")
    if "status" not in names and "progress" not in names:
        return queryset.none()
    previous = model.objects.filter(
        id=OuterRef("id"), history_date__lt=OuterRef("history_date")
    ).order_by("-history_date", "-history_id")
    condition = Q()
    if "status" in names:
        queryset = queryset.annotate(
            prev_status=Subquery(previous.values("status")[:1])
        )
        real = ~Q(status=Status.PLANNING.value)
        condition |= Q(history_type="+") & real
        condition |= ~Q(history_type="+") & real & ~Q(status=F("prev_status"))
    if "progress" in names:
        queryset = queryset.annotate(
            prev_progress=Coalesce(Subquery(previous.values("progress")[:1]), 0)
        )
        condition |= Q(progress__gt=F("prev_progress"))
    return queryset.filter(condition)


def media_is_episode(model):
    """Return True for the historical episode model."""
    return model.__name__.lower() == f"historical{MediaTypes.EPISODE.value}"
