"""Event pages."""

from datetime import timedelta

import icalendar
from django.contrib import messages
from django.contrib.auth.decorators import login_not_required, login_required
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from django.views.decorators.http import require_POST, require_safe

from apikeys.auth import calendar_user
from sports import services, tasks
from sports.models import Attendance, Event, Follow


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
    classic = request.GET.get("classic") == "1"
    if classic:
        events = events.filter(
            attendances__user=request.user, attendances__classic=True
        )
    sport = request.GET.get("sport", "").strip()[:40]
    if sport:
        events = services.of_sport(request.user, events, sport)
    rows = [(e, mine.get(e.id, "")) for e in events[:500]]
    context = {
        "rows": rows,
        "types": Event.Type.choices,
        "classic": classic,
        "sport": sport,
        "follows": Follow.objects.filter(user=request.user),
        "follow_kinds": Follow.Kind.choices,
    }
    return render(request, "sports/events.html", context)


@login_required
@require_POST
def follow_add(request):
    """Follow a competition or team."""
    name = request.POST.get("name", "").strip()[:120]
    kind = request.POST.get("kind", "")
    ident = request.POST.get("sportsdb_id", "").strip()
    if not name or kind not in Follow.Kind.values:
        messages.error(request, "A name is needed")
    elif ident and not (ident.isdecimal() and len(ident) <= 12):  # noqa: PLR2004
        messages.error(request, "The TheSportsDB id is a number")
    else:
        defaults = {"sportsdb_id": ident}
        sport = request.POST.get("sport", "").strip()[:40]
        if sport:  # following again must not forget a sport already learned
            defaults["sport"] = sport
        Follow.objects.update_or_create(
            user=request.user, kind=kind, name=name, defaults=defaults
        )
        if ident:
            tasks.sync_fixtures.delay()
    return redirect("ml_events")


@login_required
@require_POST
def follow_remove(request, follow_id):
    """Stop following."""
    Follow.objects.filter(pk=follow_id, user=request.user).delete()
    return redirect("ml_events")


@login_not_required
@require_safe
def events_ics(_, token):
    """Followed and logged events of the calendar key's owner."""
    user = calendar_user(token)
    if user is None:
        return HttpResponse(status=401)
    cal = icalendar.Calendar()
    cal.add("prodid", "-//MediaLedger//Events//EN")
    cal.add("version", "2.0")
    now = timezone.now()
    for row in services.followed_events(user):
        item = icalendar.Event()
        item.add("uid", f"sport-event-{row.id}@medialedger")
        item.add("summary", row.title)
        item.add("dtstart", row.starts_at)
        item.add("dtend", row.starts_at + timedelta(hours=2))
        item.add("dtstamp", now)
        if row.venue:
            item.add("location", row.venue)
        cal.add_component(item)
    return HttpResponse(cal.to_ical(), content_type="text/calendar")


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
        sport=post.get("sport", "").strip()[:40],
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
    context = {
        "event": event,
        "mine": mine,
        "statuses": Attendance.Status.choices,
        "seen": bool(mine) and mine.status != Attendance.Status.PLANNED,
    }
    return render(request, "sports/event.html", context)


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
            request.POST.get("moments", ""),
            classic=request.POST.get("classic") == "on",
        )
    except ValueError as e:
        messages.error(request, str(e))
    return redirect("ml_event", event_id)
