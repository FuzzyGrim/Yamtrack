"""Why a number on an entry is what it is: its changes, newest first."""

from django.apps import apps
from django.contrib.auth.decorators import login_required
from django.http import Http404
from django.shortcuts import get_object_or_404, render
from django.views.decorators.http import require_safe

from app import overview
from app.models import Episode, MediaTypes

FIELDS = ("score", "progress")
SHOWN = 20


def _source(record):
    """Say "live", "import", "manual" or "" (made by the app itself)."""
    if record.history_change_reason in (overview.IMPORTED, overview.LIVE):
        return record.history_change_reason
    return "manual" if record.history_user_id else ""


def _changes(entry, field):
    """Return (when, value, source) for each time the field changed."""
    if field == "progress" and entry.item.media_type in ("tv", "season"):
        # a show's progress is its watched episodes, so each one is a change
        lookup = (
            "related_season__related_tv"
            if entry.item.media_type == "tv"
            else "related_season"
        )
        ids = Episode.objects.filter(**{lookup: entry}).values_list("id", flat=True)
        records = (
            Episode.history.filter(id__in=list(ids), history_type="+")
            .select_related(None)
            .order_by("-history_date")[:SHOWN]
        )
        numbers = dict(
            Episode.objects.filter(id__in=[r.id for r in records]).values_list(
                "id", "item__episode_number"
            )
        )
        return [
            (r.history_date, f"episode {numbers.get(r.id, '?')}", _source(r))
            for r in records
        ]
    rows, previous = [], None
    for record in entry.history.order_by("history_date", "history_id"):
        value = getattr(record, field, None)
        if value != previous:
            rows.append((record.history_date, value, _source(record)))
        previous = value
    return rows[::-1][:SHOWN]


@login_required
@require_safe
def why(request, media_type, pk, field):
    """Return the small list behind one number of your own entry."""
    if field not in FIELDS or media_type not in MediaTypes.values:
        raise Http404
    if media_type == MediaTypes.EPISODE.value:
        raise Http404
    model = apps.get_model("app", media_type)
    entry = get_object_or_404(
        model.objects.select_related("item"), pk=pk, user=request.user
    )
    return render(request, "ledger/_why_rows.html", {"rows": _changes(entry, field)})
