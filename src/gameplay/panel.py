"""What the game page shows from the gameplay app."""

from datetime import timedelta

from django.db.models import Q
from django.utils import timezone

from app.models import Game
from catalog.models import Kind
from gameplay.models import Achievement, GameIdentity, PlayMode, Run


def shown_ranks(user, hidden_works, work_id=None):
    """Return {work: identities with their latest ranks} for a visitor's page.

    Games the owner hid (from this viewer, or with the game's hide switch) stay out.
    """
    identities = (
        GameIdentity.objects.filter(user=user)
        .exclude(work_id__in=hidden_works)
        .exclude(
            work__item__in=Game.objects.filter(user=user, hidden=True).values("item")
        )
        .select_related("work")
        .prefetch_related("snapshots")
        .order_by("work__title", "platform", "pk")
    )
    if work_id is not None:
        identities = identities.filter(work_id=work_id)
    games = {}
    for identity in identities:
        latest = {}
        for snap in identity.snapshots.all():  # newest first
            latest.setdefault(snap.label, snap)
        games.setdefault(identity.work, []).append(
            {"identity": identity, "ranks": list(latest.values())}
        )
    return games


GRID_WEEKS = 5


def day_grid(user, work):
    """Return weeks of days, Monday first, with the hours marked by hand."""
    today = timezone.localdate()
    start = today - timedelta(days=today.weekday() + 7 * (GRID_WEEKS - 1))
    marked, locked = {}, set()
    for run in Run.objects.filter(
        user=user,
        work=work,
        source__in=("manual", "grid"),
        started_on__gte=start,
        hours__gt=0,
    ):
        if run.ended_on in (None, run.started_on):
            marked[run.started_on] = marked.get(run.started_on, 0) + float(run.hours)
            if run.source == "manual":
                locked.add(run.started_on)
    days = [start + timedelta(days=n) for n in range((today - start).days + 1)]
    cells = [{"day": d, "hours": marked.get(d, 0), "locked": d in locked} for d in days]
    return [cells[i : i + 7] for i in range(0, len(cells), 7)]


def panel(user, work):
    """Return the context for the game section, or None for non-games."""
    if work.kind != Kind.GAME:
        return None
    modes = {m.kind: m for m in PlayMode.objects.filter(user=user, work=work)}
    achieved = Achievement.objects.filter(user=user, work=work)
    return {
        "modes": [
            {
                "kind": kind,
                "label": label,
                "current": modes.get(kind),
                "statuses": PlayMode.STATUSES[kind],
            }
            for kind, label in PlayMode.Kind.choices
        ],
        "completions": PlayMode.Completion.choices,
        "weeks": day_grid(user, work),
        "runs": Run.objects.filter(user=user, work=work)[:20],
        "identities": [
            {"identity": i, "latest": i.snapshots.all()[:6]}
            for i in GameIdentity.objects.filter(user=user, work=work)
        ],
        "achievements": achieved[:40],
        "achievement_total": achieved.count(),
        # one typed in by hand is one you have, with or without a date
        "achievement_unlocked": achieved.filter(
            Q(unlocked_at__isnull=False) | Q(source="manual")
        ).count(),
    }
