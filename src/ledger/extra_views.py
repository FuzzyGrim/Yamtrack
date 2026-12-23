"""What next, parity report and courses."""

import requests
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_http_methods, require_POST

from catalog.models import Kind, Work
from ledger import lookup, parity, suggest
from ledger.models import Fit, Progress

MAX_UPLOAD = 5 * 1024 * 1024


@login_required
def what_next(request):
    """Suggest something unstarted that you want, planned or own."""
    kind = request.GET.get("kind", "")
    owned = request.GET.get("owned") == "1"
    mood = request.GET.get("mood", "")
    length = request.GET.get("length", "")
    context = {
        "rows": suggest.what_next(
            request.user, kind, owned_only=owned, mood=mood, length=length
        ),
        "kinds": Kind.choices,
        "kind": kind,
        "owned": owned,
        "moods": Fit.MOODS,
        "mood": mood,
        "lengths": [(value, row[0]) for value, row in suggest.LENGTHS.items()],
        "length": length,
    }
    return render(request, "ledger/what_next.html", context)


@login_required
@require_POST
def set_fit(request, work_id):
    """Save how long a work takes and the moods it suits."""
    work = get_object_or_404(Work, pk=work_id)
    text = request.POST.get("hours", "").strip().replace(",", ".")
    try:
        hours = float(text) if text else 0
    except ValueError:
        hours = -1
    if not 0 <= hours <= 10_000:  # noqa: PLR2004 - also refuses nan and inf
        messages.error(request, "Hours must be a number.")
        return redirect("ml_work", work.id)
    moods = [m for m in request.POST.getlist("mood") if m in Fit.MOODS]
    Fit.objects.update_or_create(
        user=request.user,
        work=work,
        defaults={"minutes": round(hours * 60) or None, "moods": moods},
    )
    return redirect("ml_work", work.id)


@login_required
@require_http_methods(["GET", "POST"])
def parity_report(request):
    """Upload another service's export; list what is missing here. Nothing is saved."""
    report = None
    if request.method == "POST":
        upload = request.FILES.get("file")
        if upload is None or upload.size > MAX_UPLOAD:
            messages.error(request, "Choose an export file of at most 5 MB")
        else:
            try:
                report = parity.compare(request.user, upload.read())
            except ValueError as e:
                messages.error(request, str(e))
    return render(request, "ledger/parity.html", {"report": report})


@login_required
@require_http_methods(["GET", "POST"])
def courses(request):
    """List your courses and add one by title."""
    if request.method == "POST":
        title = request.POST.get("title", "").strip()[:200]
        if not title:
            messages.error(request, "A title is needed")
            return redirect("ml_courses")
        work = Work.objects.filter(
            kind=Kind.COURSE, title__iexact=title
        ).first() or Work.objects.create(kind=Kind.COURSE, title=title)
        Progress.objects.get_or_create(
            user=request.user,
            work=work,
            mode="default",
            defaults={"status": "Planning"},
        )
        return redirect("ml_work", work.id)
    rows = Progress.objects.filter(
        user=request.user, work__kind=Kind.COURSE
    ).select_related("work")
    return render(
        request, "ledger/courses.html", {"rows": rows.order_by("work__title")}
    )


@login_required
@require_http_methods(["GET", "POST"])
def lookup_identifier(request):
    """Preview a DOI, arXiv id or ISBN; posting adds it to your plans."""
    text = (request.POST or request.GET).get("q", "").strip()
    record = None
    if text:
        try:
            record = lookup.lookup(text)
        except ValueError as e:
            messages.error(request, str(e))
        except requests.RequestException:
            messages.error(request, "The lookup service did not answer.")
    if record and request.method == "POST":
        work = lookup.add(record)
        Progress.objects.get_or_create(
            user=request.user,
            work=work,
            mode="default",
            defaults={"status": "Planning"},
        )
        return redirect("ml_work", work.id)
    return render(request, "ledger/lookup.html", {"q": text, "record": record})
