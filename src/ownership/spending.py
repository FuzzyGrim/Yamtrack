"""What you pay: subscriptions, leaving titles and cost per hour."""

from collections import defaultdict
from datetime import timedelta
from decimal import Decimal

from django.db.models import Count, Sum
from django.utils import timezone

from app.models import Game
from catalog.models import Work
from gameplay.models import Run
from ledger.models import Experience, Fit
from ownership.models import Entitlement, Possession, Subscription

LEAVING_DAYS = 60


def monthly_totals(user):
    """Return {currency: monthly cost} of the subscriptions still running."""
    totals = defaultdict(Decimal)
    today = timezone.localdate()
    for row in Subscription.objects.filter(user=user):
        if row.monthly is None or (row.ends_on and row.ends_on < today):
            continue
        totals[row.currency] += row.monthly
    return dict(totals)


def leaving(user, days=LEAVING_DAYS):
    """Subscription titles that leave within the next days, soonest first."""
    today = timezone.localdate()
    return (
        Entitlement.objects.filter(
            user=user,
            status=Entitlement.Status.ACTIVE,
            leaves_on__range=(today, today + timedelta(days=days)),
        )
        .select_related("work")
        .order_by("leaves_on", "work__title")
    )


def hours_by_work(user, work_ids):
    """Return {work_id: hours}: tracked playtime, runs, or length times logs."""
    hours = defaultdict(float)
    played = (
        Game.objects.filter(user=user, item__work__in=work_ids)
        .values_list("item__work")
        .annotate(total=Sum("progress"))
    )
    for work_id, minutes in played:
        hours[work_id] = (minutes or 0) / 60
    runs = (
        Run.objects.filter(user=user, work__in=work_ids)
        .values_list("work")
        .annotate(total=Sum("hours"))
    )
    for work_id, total in runs:
        # runs and tracked playtime often describe the same hours: take the larger
        hours[work_id] = max(hours[work_id], float(total or 0))
    logs = dict(
        Experience.objects.filter(user=user, work__in=work_ids, revoked_at=None)
        .values_list("work")
        .annotate(n=Count("id"))
        .order_by()
    )
    for fit in Fit.objects.filter(user=user, work__in=work_ids, minutes__gt=0):
        if not hours[fit.work_id]:
            hours[fit.work_id] = fit.minutes * logs.get(fit.work_id, 0) / 60
    return hours


def cost_rows(user):
    """Return one row per work and currency you paid for, dearest hour first."""
    spent = defaultdict(Decimal)
    for model in (Entitlement, Possession):
        rows = model.objects.filter(user=user, price__gt=0)
        for work_id, currency, price in rows.values_list(
            "work_id", "currency", "price"
        ):
            spent[work_id, currency] += price
    ids = {work_id for work_id, _ in spent}
    hours = hours_by_work(user, ids)
    works = {w.id: w for w in Work.objects.filter(pk__in=ids)}
    rows = []
    for (work_id, currency), price in spent.items():
        played = round(hours.get(work_id, 0), 1)
        rows.append(
            {
                "work": works[work_id],
                "currency": currency,
                "price": price,
                "hours": played,
                "per_hour": (price / Decimal(str(played))).quantize(Decimal("0.01"))
                if played
                else None,
            }
        )
    rows.sort(
        key=lambda r: (r["per_hour"] is None, -(r["per_hour"] or 0), r["work"].title)
    )
    return rows
