"""Duplicate works: list them and merge."""

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from catalog import merge
from catalog.models import Work


@login_required
def duplicates(request):
    """List groups of works that look like the same thing."""
    return render(
        request, "ledger/duplicates.html", {"groups": merge.find_duplicates()}
    )


@login_required
@require_POST
def merge_works(request):
    """Merge the chosen works into the first one."""
    ids = [int(i) for i in request.POST.getlist("work") if i.isdigit()]
    works = {w.id: w for w in Work.objects.filter(id__in=ids)}
    ordered = [works[i] for i in ids if i in works]
    if len(ordered) < 2:  # noqa: PLR2004
        messages.error(request, "Pick at least two works.")
        return redirect("ml_duplicates")
    target = get_object_or_404(Work, pk=request.POST.get("target", ordered[0].id))
    for work in ordered:
        if work.pk != target.pk:
            merge.merge(target, work)
    messages.success(request, f"Merged into {target.title}.")
    return redirect("ml_duplicates")
