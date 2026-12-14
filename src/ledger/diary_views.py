"""Diary, reviews and videos pages."""

from django.contrib.auth.decorators import login_required
from django.shortcuts import render

from ledger import diary

STATUSES = ["Completed", "In progress", "Planning", "Paused", "Dropped"]


@login_required
def diary_page(request):
    """Show reviews first, or the dated diary with ?tab=diary."""
    tab = request.GET.get("tab", "reviews")
    context = {"tab": tab}
    if tab == "diary":
        context["months"] = diary.diary(request.user)
    else:
        status = request.GET.get("status", "")
        context["reviews"] = diary.reviews(request.user, status)
        context["status"] = status
        context["statuses"] = STATUSES
    return render(request, "ledger/diary.html", context)


@login_required
def videos_page(request):
    """List videos, grouped by channel."""
    return render(request, "ledger/videos.html", {"rows": diary.videos(request.user)})
