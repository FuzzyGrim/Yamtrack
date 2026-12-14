"""A series that mostly sits inside one franchise becomes that franchise's child."""

from collections import Counter

from relations.models import Franchise, FranchiseMembership

SHARE = 0.5


def nest_series():
    """Set parent on loose series whose works mostly share one franchise."""
    nested = 0
    for node in Franchise.objects.filter(kind=Franchise.Kind.SERIES, parent=None):
        works = list(node.members.values_list("work", flat=True))
        votes = Counter(
            FranchiseMembership.objects.filter(
                work__in=works, franchise__kind=Franchise.Kind.FRANCHISE
            ).values_list("franchise", flat=True)
        )
        if not votes:
            continue
        top, count = votes.most_common(1)[0]
        if count >= len(works) * SHARE:
            node.parent_id = top
            node.save(update_fields=["parent"])
            nested += 1
    return nested
