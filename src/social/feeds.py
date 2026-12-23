"""The plans calendar, read by calendar apps with a calendar key."""

from datetime import timedelta

import icalendar
from django.contrib.auth.decorators import login_not_required
from django.http import HttpResponse
from django.utils import timezone
from django.views.decorators.http import require_safe

from apikeys.auth import calendar_user
from social import access


@login_not_required
@require_safe
def plans_ics(_, token):
    """Dated plan works of the calendar key's owner as all-day events."""
    user = calendar_user(token)
    if user is None:
        return HttpResponse(status=401)
    cal = icalendar.Calendar()
    cal.add("prodid", "-//MediaLedger//Plans//EN")
    cal.add("version", "2.0")
    now = timezone.now()
    for item in access.dated_items(user):
        event = icalendar.Event()
        event.add("uid", f"plan-item-{item.id}@medialedger")
        event.add("summary", f"{item.work.title} ({item.plan.title})")
        event.add("dtstart", item.planned_for)
        event.add("dtend", item.planned_for + timedelta(days=1))
        event.add("dtstamp", now)
        cal.add_component(event)
    return HttpResponse(cal.to_ical(), content_type="text/calendar")
