"""Move games out of Planning that were only added because you own them."""

from app.mixins import disable_fetch_releases
from app.models import Game, Status
from ledger.models import Progress
from ownership.models import Entitlement
from ownership.state import OWNED_KINDS

TARGETS = (Status.BACKLOG.value, Status.OWNED.value)


def candidates(user):
    """Planning games you own and have never started (no progress)."""
    owned = Entitlement.objects.filter(
        user=user, status=Entitlement.Status.ACTIVE, kind__in=OWNED_KINDS
    ).values("work__item")
    return Game.objects.filter(
        user=user, status=Status.PLANNING.value, progress=0, item__in=owned
    )


def reshelf(user, target):
    """Set every candidate to target (Backlog or Owned). Returns how many moved."""
    if target not in TARGETS:
        msg = f"Target must be one of {', '.join(TARGETS)}"
        raise ValueError(msg)
    moved = 0
    with disable_fetch_releases():
        for game in candidates(user).select_related("item"):
            game.status = target
            game.save()
            Progress.objects.filter(
                user=user, work__item=game.item, mode="default"
            ).update(status=target)
            moved += 1
    return moved
