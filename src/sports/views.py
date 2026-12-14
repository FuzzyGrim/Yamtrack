"""Event pages."""

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from django.views.decorators.http import require_POST

from sports import services
from sports.models import Attendance, Event


@login_required
def event_list(request):
    """All events with my status on each."""
    mine = dict(
        Attendance.objects.filter(user=request.user).values_list("event_id", "status")
    )
    kind = request.GET.get("type", "")
    events = (
        Event.objects.filter(type=kind)
        if kind in Event.Type.values
        else Event.objects.all()
    )
    rows = [(e, mine.get(e.id, "")) for e in events[:500]]
    return render(
        request, "sports/events.html", {"rows": rows, "types": Event.Type.choices}
    )


@login_required
@require_POST
def event_add(request):
    """Add an event by hand."""
    post = request.POST
    starts = parse_datetime(post.get("starts_at", ""))
    if not post.get("title") or starts is None:
        messages.error(request, "Title and a start time (YYYY-MM-DD HH:MM) are needed")
        return redirect("ml_events")
    if timezone.is_naive(starts):
        starts = timezone.make_aware(starts)
    people = [p.strip() for p in post.get("participants", "").split(",") if p.strip()]
    event = services.add_event(
        title=post["title"][:200],
        type=post.get("type", "match"),
        competition=post.get("competition", "")[:120],
        season=post.get("season", "")[:40],
        venue=post.get("venue", "")[:200],
        starts_at=starts,
        participants=people,
        result=post.get("result", "")[:200],
    )
    return redirect("ml_event", event.id)


@login_required
def event_detail(request, event_id):
    """One event and my attendance."""
    event = get_object_or_404(Event, pk=event_id)
    mine = Attendance.objects.filter(user=request.user, event=event).first()
    return render(
        request,
        "sports/event.html",
        {"event": event, "mine": mine, "statuses": Attendance.Status.choices},
    )


@login_required
@require_POST
def event_attend(request, event_id):
    """Set my status for an event."""
    event = get_object_or_404(Event, pk=event_id)
    try:
        services.attend(
            request.user,
            event,
            request.POST.get("status", ""),
            request.POST.get("rating"),
            request.POST.get("note", ""),
        )
    except ValueError as e:
        messages.error(request, str(e))
    return redirect("ml_event", event_id)
