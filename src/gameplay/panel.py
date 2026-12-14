"""What the game page shows from the gameplay app."""

from catalog.models import Kind
from gameplay.models import Achievement, GameIdentity, PlayMode, Run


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
        "runs": Run.objects.filter(user=user, work=work)[:20],
        "identities": [
            {"identity": i, "latest": i.snapshots.all()[:6]}
            for i in GameIdentity.objects.filter(user=user, work=work)
        ],
        "achievements": achieved[:40],
        "achievement_total": achieved.count(),
        "achievement_unlocked": achieved.exclude(unlocked_at=None).count(),
    }
