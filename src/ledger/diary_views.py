"""Diary, reviews and videos pages."""

from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render

from catalog.models import Kind, Work
from ledger import diary
from ledger.models import Progress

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
def podcasts_page(request):
    """List podcasts, add one by title and log a listen."""
    if request.method == "POST":
        title = request.POST.get("title", "").strip()[:300]
        if title:
            shows = Work.objects.filter(kind=Kind.PODCAST)
            work = shows.filter(title__iexact=title).first() or shows.create(
                kind=Kind.PODCAST, title=title
            )
            Progress.objects.get_or_create(
                user=request.user,
                work=work,
                mode="default",
                defaults={"status": "In progress"},
            )
        return redirect("ml_podcasts")
    return render(
        request, "ledger/podcasts.html", {"rows": diary.podcasts(request.user)}
    )


@login_required
def videos_page(request):
    """List videos, grouped by channel."""
    return render(request, "ledger/videos.html", {"rows": diary.videos(request.user)})
