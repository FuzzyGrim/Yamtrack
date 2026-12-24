"""Import reports, undo, and rating what was imported."""

from datetime import datetime, time
from urllib.parse import urlencode

from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.dateparse import parse_date
from django.utils.translation import gettext as _
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from integrations import importrun
from integrations.models import ImportRun

RATINGS = range(1, 11)


def _rows(record, entries):
    """Attach the live media row (or None) to the [model, pk, title] entries."""
    found = {}
    for name in {m for m, _pk, _title in entries}:
        pks = [pk for m, pk, _title in entries if m == name]
        for obj in importrun.live(name, record.user).filter(pk__in=pks):
            found[name, obj.pk] = obj
    return [
        {"model": m, "pk": pk, "title": title, "media": found.get((m, pk))}
        for m, pk, title in entries
    ]


@require_GET
def runs(request):
    """List my imports."""
    return render(
        request,
        "integrations/runs.html",
        {"runs": ImportRun.objects.filter(user=request.user)},
    )


@require_GET
def report(request, run_id):
    """Show what one import matched, was unsure about and failed on."""
    record = get_object_or_404(ImportRun, pk=run_id, user=request.user)
    unsure, failed = importrun.lines(record)
    return render(
        request,
        "integrations/report.html",
        {
            "run": record,
            "added": _rows(record, record.created),
            "changed": _rows(record, record.changed),
            "unsure": unsure,
            "failed": failed,
            "search_url": reverse("search"),
        },
    )


@require_POST
def undo(request, run_id):
    """Undo one import."""
    record = get_object_or_404(ImportRun, pk=run_id, user=request.user)
    kept = importrun.undo(record)
    if record.undone_at:
        messages.success(request, _("Import undone."))
    if kept:
        messages.warning(
            request,
            _("%(n)s entries you edited since were left as they are.") % {"n": kept},
        )
    return redirect("import_report", run_id=record.pk)


@require_POST
def remove_entry(request, run_id):
    """Fix a wrong match: remove one entry that this import added."""
    record = get_object_or_404(ImportRun, pk=run_id, user=request.user)
    name, pk = request.POST.get("model", ""), request.POST.get("pk", "")
    added = [e for e in record.created if e[0] == name and str(e[1]) == pk]
    if added:
        importrun.live(name, request.user).filter(pk=pk).delete()
        record.created = [e for e in record.created if e not in added]
        record.save(update_fields=["created"])
        messages.success(request, _("Removed."))
    return redirect("import_report", run_id=record.pk)


def _queue(user, run_id):
    """Return unrated media, limited to one import when run_id is given."""
    added = None
    if run_id and run_id.isdigit():
        record = get_object_or_404(ImportRun, pk=run_id, user=user)
        added = {(m, pk) for m, pk, _title in record.created}
    rows = []
    for name in importrun.MODELS:
        if name in ("season", "episode"):
            continue
        query = importrun.live(name, user).filter(score=None).exclude(status="Planning")
        if added is not None:
            query = query.filter(pk__in=[pk for m, pk in added if m == name])
        rows += [(name, media) for media in query]
    rows.sort(key=lambda r: r[1].created_at, reverse=True)
    return rows


@require_http_methods(["GET", "POST"])
def triage(request):
    """Rate and date one title at a time; skip with a swipe or the button."""
    run_id = request.GET.get("run", "")
    at = request.GET.get("at", "0")
    at = int(at) if at.isdigit() else 0
    if request.method == "POST":
        name, pk = request.POST.get("model", ""), request.POST.get("pk", "")
        if name in importrun.MODELS and pk.isdigit():
            media = get_object_or_404(importrun.live(name, request.user), pk=pk)
            _rate(media, name, request.POST)
        response = redirect("import_triage")
        response["Location"] += "?" + urlencode({"run": run_id, "at": at})
        return response
    rows = _queue(request.user, run_id)
    name, media = rows[at] if at < len(rows) else (None, None)
    return render(
        request,
        "integrations/triage.html",
        {
            "model": name,
            "media": media,
            # TV shows take their dates from their episodes
            "dated": name not in (None, "tv"),
            "left": max(len(rows) - at, 0),
            "run_id": run_id,
            "at": at,
            "ratings": RATINGS,
        },
    )


def _rate(media, name, post):
    """Store the rating and finish date sent from the triage card."""
    score = post.get("score", "")
    if score.isdigit() and int(score) in RATINGS:
        media.score = int(score)
    when = parse_date(post.get("date", "") or "")
    if when and name != "tv":
        stamp = timezone.make_aware(datetime.combine(when, time(12)))
        media.end_date = stamp
    media.save()
