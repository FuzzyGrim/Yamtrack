"""Field-level resolution and refresh with user locks."""

from catalog.models import FieldClaim

USER = "user"


def resolve(work, field, priority=()):
    """Return the winning value: a user-locked claim, else the best source."""
    claims = list(FieldClaim.objects.filter(work=work, field=field))
    if not claims:
        return None
    locked = [c for c in claims if c.user_locked]
    if locked:
        return locked[0].value
    rank = {s: i for i, s in enumerate(priority)}
    claims.sort(key=lambda c: (rank.get(c.source, len(rank)), -c.confidence))
    return claims[0].value


def set_user_value(work, field, value):
    """Store a user edit and lock it against provider refreshes."""
    FieldClaim.objects.update_or_create(
        work=work,
        field=field,
        source=USER,
        defaults={"value": value, "user_locked": True, "confidence": 1.0},
    )


def record_provider_value(work, field, value, source, confidence=1.0):
    """Store a provider's value. Never touches a locked claim."""
    if FieldClaim.objects.filter(work=work, field=field, user_locked=True).exists():
        locked_here = FieldClaim.objects.filter(
            work=work, field=field, source=source, user_locked=True
        ).exists()
        if locked_here:
            return None
    claim, _ = FieldClaim.objects.update_or_create(
        work=work,
        field=field,
        source=source,
        defaults={"value": value, "confidence": confidence},
    )
    return claim
