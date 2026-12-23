"""Daily reminders for works planned for today."""

from django.urls import reverse
from django.utils import timezone

from config.jobs import shared_task
from events.notifications import send_user_notification
from social import access
from social.models import PlanItem


@shared_task(name="Plan reminders")
def plan_reminders():
    """Tell everybody on a plan what is planned for today. Runs once a day."""
    due = PlanItem.objects.filter(
        planned_for=timezone.localdate(), done=False
    ).select_related("plan__owner", "work")
    sent = 0
    for item in due:
        plan = item.plan
        people = {plan.owner} | {m.user for m in plan.members.select_related("user")}
        for user in people:
            text = f"Today: {item.work.title} ({plan.title})"
            access.notify(user, text, reverse("ml_plan", args=[plan.id]))
            urls = [u.strip() for u in user.notification_urls.splitlines() if u.strip()]
            if urls:
                send_user_notification(user, urls, "MediaLedger plan", text)
            sent += 1
    return sent
