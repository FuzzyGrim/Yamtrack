"""Derived ownership state. Subscription and server presence never mean owned."""

from ownership.models import Availability, Entitlement, Possession

OWNED_KINDS = {"purchase", "key", "free_claim"}
LABELS = {
    "purchase": "Owned",
    "key": "Owned",
    "free_claim": "Owned (free claim)",
    "free_to_play": "Free to play",
    "subscription": "Via subscription",
    "family_share": "Shared",
}


def state(user, work):
    """Return owned flag and the labelled chips for one work."""
    chips = []
    owned = False
    for p in Possession.objects.filter(user=user, work=work):
        if p.disposed_on:
            chips.append({"label": "Previously owned", "detail": p.form})
        else:
            owned = True
            chips.append({"label": "Owned (physical)", "detail": p.form})
    for e in Entitlement.objects.filter(user=user, work=work):
        if e.status != Entitlement.Status.ACTIVE:
            chips.append({"label": "Previously owned", "detail": e.store})
            continue
        if e.kind in OWNED_KINDS:
            owned = True
        chips.append({"label": LABELS.get(e.kind, "Owned"), "detail": e.store})
    chips.extend(
        {"label": "On server", "detail": a.system}
        for a in Availability.objects.filter(user=user, work=work)
    )
    return {"owned": owned, "chips": chips}
