"""What every work page shows about one work for one user."""

from catalog.models import Work
from ledger.models import Opinion
from ownership import standing, state
from relations.models import FranchiseMembership, Relation


def for_item(source, media_type, media_id, season_number=None):
    """Return the catalog work behind a provider media, or None."""
    return Work.objects.filter(
        item__source=source,
        item__media_type=media_type,
        item__media_id=media_id,
        item__season_number=season_number,
        item__episode_number=None,
    ).first()


def context(user, work):
    """Return standing, availability and connections of a work."""
    franchise_ids = FranchiseMembership.objects.filter(work=work).values("franchise")
    return {
        "work": work,
        "where": standing.standing(user, work),
        "ownership": state.state(user, work),
        "standing": Opinion.objects.filter(
            user=user, work=work, experience=None
        ).first(),
        "relations": Relation.objects.filter(from_work=work)
        .exclude(status="rejected")
        .select_related("to_work"),
        "addons": Relation.objects.filter(to_work=work, type=Relation.Type.ADDON)
        .exclude(status="rejected")
        .select_related("from_work")
        .order_by("from_work__title"),
        "franchise_works": FranchiseMembership.objects.filter(
            franchise__in=franchise_ids
        )
        .exclude(work=work)
        .select_related("work", "franchise"),
    }
