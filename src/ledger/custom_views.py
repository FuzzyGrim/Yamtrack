"""Your own media types: a name you choose, and titles filed under it."""

from datetime import datetime, time

from django.contrib.auth.decorators import login_required
from django.db.models import Q
from django.shortcuts import redirect, render
from django.utils import timezone
from django.utils.dateparse import parse_date
from django.views.decorators.http import require_http_methods

from catalog.models import Kind, Work
from ledger import services
from ledger.models import Progress


def _mine(user):
    """Return your custom works grouped by type name."""
    works = (
        Work.objects.filter(
            Q(experiences__user=user) | Q(progress__user=user), kind=Kind.OTHER
        )
        .distinct()
        .order_by("title")
    )
    groups = {}
    for work in works:
        groups.setdefault(work.facets[0] if work.facets else "Other", []).append(work)
    return dict(sorted(groups.items()))


@login_required
@require_http_methods(["GET", "HEAD", "POST"])
def custom(request):
    """List your types, and add a title to one (new names make a new type)."""
    if request.method == "POST":
        name = request.POST.get("type", "").strip()[:40]
        title = request.POST.get("title", "").strip()[:300]
        if name and title:
            groups = _mine(request.user)
            name = next((g for g in groups if g.lower() == name.lower()), name)
            work = next(
                (w for w in groups.get(name, []) if w.title.lower() == title.lower()),
                None,
            ) or Work.objects.create(kind=Kind.OTHER, title=title, facets=[name])
            when = parse_date(request.POST.get("date", "") or "")
            if when:
                noon = timezone.make_aware(datetime.combine(when, time(12)))
                services.log_experience(request.user, work, noon)
            else:
                Progress.objects.get_or_create(
                    user=request.user,
                    work=work,
                    mode="default",
                    defaults={"status": "Planning"},
                )
            return redirect("ml_work", work.id)
    return render(request, "ledger/custom.html", {"groups": _mine(request.user)})
