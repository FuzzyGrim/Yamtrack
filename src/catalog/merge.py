"""Find and merge duplicate works."""

from django.db import transaction
from django.db.models import Q

from catalog.models import Edition, ExternalId, FieldClaim, Part, Work
from catalog.normalize import normalize_title
from ledger.models import Experience, Opinion, Progress
from ownership.models import Availability, Entitlement, Possession
from relations.models import FranchiseMembership, Relation
from social.models import EntryShare
from social.privacy import RANK


def find_duplicates():
    """Return groups of works (as lists) that share a kind and a normalised title."""
    groups = {}
    for work in Work.objects.all().order_by("id"):
        # ! and ? count, so "Title!" and "Title!!" (two seasons) stay apart
        marks = "".join(c for c in work.title if c in "!?")
        key = (work.kind, normalize_title(work.title), marks)
        groups.setdefault(key, []).append(work)
    return [g for key, g in groups.items() if len(g) > 1 and key[1]]


def _drop_conflicts(model, source, target, fields):
    """Delete rows on source whose unique key already exists on target."""
    seen = {
        tuple(getattr(r, f) for f in fields)
        for r in model.objects.filter(**{target[0]: target[1]})
    }
    for row in model.objects.filter(**{source[0]: source[1]}):
        if tuple(getattr(row, f) for f in fields) in seen:
            row.delete()


def _merge_shares(target, source):
    """Move sharing choices; where both works have one, the more private wins."""
    for row in EntryShare.objects.filter(work=source):
        other = EntryShare.objects.filter(
            user_id=row.user_id, work=target, field=row.field
        ).first()
        if other is not None and RANK[other.audience] <= RANK[row.audience]:
            row.delete()
            continue
        if other is not None:
            other.delete()
        row.work = target
        row.save(update_fields=["work"])


@transaction.atomic
def merge(target, source):
    """Move everything from source onto target, then delete source."""
    if target.pk == source.pk:
        msg = "Cannot merge a work into itself"
        raise ValueError(msg)
    s, t = ("work", source), ("work", target)
    _drop_conflicts(Progress, s, t, ("user_id", "mode"))
    standing = Opinion.objects.filter(work=target, experience=None).values_list(
        "user_id", flat=True
    )
    Opinion.objects.filter(
        work=source, experience=None, user_id__in=list(standing)
    ).delete()
    _drop_conflicts(Availability, s, t, ("user_id", "system", "system_item_id"))
    _drop_conflicts(FieldClaim, s, t, ("field", "source"))
    kept = set(
        FranchiseMembership.objects.filter(work=target).values_list(
            "franchise_id", flat=True
        )
    )
    FranchiseMembership.objects.filter(work=source, franchise_id__in=kept).delete()
    _merge_shares(target, source)
    for model in (
        Experience,
        Opinion,
        Progress,
        Possession,
        Entitlement,
        Availability,
        Edition,
        Part,
        ExternalId,
        FieldClaim,
        FranchiseMembership,
    ):
        model.objects.filter(work=source).update(work=target)
    for rel in Relation.objects.filter(Q(from_work=source) | Q(to_work=source)):
        start = target if rel.from_work_id == source.pk else rel.from_work
        end = target if rel.to_work_id == source.pk else rel.to_work
        taken = Relation.objects.filter(
            from_work=start, to_work=end, type=rel.type
        ).exists()
        if start.pk == end.pk or taken:
            rel.delete()
        else:
            rel.from_work, rel.to_work = start, end
            rel.save()
    if source.item_id and not target.item_id:
        item_id, source.item = source.item_id, None
        source.save(update_fields=["item"])
        target.item_id = item_id
        target.save(update_fields=["item"])
    source.delete()
    return target
