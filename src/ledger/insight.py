"""Rewind, taste profile and the catch-up digest, all from your own rows."""

from collections import Counter, defaultdict

from django.db.models.functions import Coalesce

from catalog.models import Kind, Work
from events.notifications import send_user_notification
from ledger import queues
from ledger.models import Experience, Opinion
from listens import stats

SUBJECT_WORK = Coalesce("work_id", "edition__work_id", "part__work_id")
TOP = 10


def _work_ratings(user):
    """Return {work_id: rating}; a standing opinion beats a single viewing."""
    rows = (
        Opinion.objects.filter(user=user, rating__isnull=False)
        .annotate(subject_id=SUBJECT_WORK)
        .order_by("updated_at")
        .values_list("subject_id", "rating", "experience_id")
    )
    ratings, standing = {}, set()
    for work_id, rating, experience_id in rows:
        if experience_id is None:
            standing.add(work_id)
        elif work_id in standing:
            continue
        ratings[work_id] = float(rating)
    return ratings


def rewind(user, year, month=None):
    """Return a year (or one month) across every medium, None when it is empty."""
    start, end = stats.month_range(year, month) if month else stats.year_range(year)
    seen = list(
        Experience.objects.filter(
            user=user,
            ended_at__gte=start,
            ended_at__lt=end,
            revoked_at=None,
            superseded_by=None,
        )
        .annotate(subject_id=SUBJECT_WORK)
        .values_list("subject_id", "ended_at")
    )
    listens = stats.listens(user, start, end)
    heard = listens.count()
    if not seen and not heard:
        return None

    entries = Counter(work_id for work_id, _ in seen)
    works = Work.objects.in_bulk(entries)
    ratings = _work_ratings(user)
    kinds = defaultdict(list)
    for work in works.values():
        kinds[work.kind].append(work)
    media = [
        {
            "label": label,
            "titles": len(kinds[kind]),
            "entries": sum(entries[w.pk] for w in kinds[kind]),
            "best": [
                {"title": w.title, "rating": ratings.get(w.pk)}
                for w in sorted(
                    kinds[kind],
                    key=lambda w: (-ratings.get(w.pk, 0), -entries[w.pk], w.title),
                )[:TOP]
            ],
        }
        for kind, label in Kind.choices
        if kinds.get(kind)
    ]
    months = Counter(at.astimezone(start.tzinfo).month for _, at in seen)
    return {
        "year": year,
        "media": media,
        "entries": len(seen),
        "months": [
            {"month": start.replace(month=m), "n": months[m]} for m in sorted(months)
        ],
        "listens": heard,
        "hours": stats.hours(listens) if heard else 0,
        "artists": stats.top_artists(listens, TOP) if heard else [],
    }


def taste(user):
    """Return average rating per medium, facet and tag from your own ratings."""
    ratings = _work_ratings(user)
    works = Work.objects.in_bulk(ratings)
    tags = defaultdict(set)
    for work_id, own in (
        Opinion.objects.filter(user=user)
        .annotate(subject_id=SUBJECT_WORK)
        .values_list("subject_id", "tags")
    ):
        tags[work_id].update(str(tag) for tag in own or [])
    groups = {
        "Media": defaultdict(list),
        "Facets": defaultdict(list),
        "Tags": defaultdict(list),
    }
    for work_id, work in works.items():
        score = ratings[work_id]
        groups["Media"][work.get_kind_display()].append(score)
        for facet in work.facets or []:
            groups["Facets"][str(facet)].append(score)
        for tag in tags[work_id]:
            groups["Tags"][tag].append(score)
    return [
        {
            "name": name,
            "rows": sorted(
                (
                    {"label": label, "n": len(s), "average": round(sum(s) / len(s), 2)}
                    for label, s in found.items()
                ),
                key=lambda r: (-r["average"], -r["n"], r["label"]),
            ),
        }
        for name, found in groups.items()
        if found
    ]


def send_catch_up_digest(users):
    """Push each user's catch-up list through their Apprise URLs; return the count."""
    sent = 0
    for user in users:
        urls = [u.strip() for u in user.notification_urls.splitlines() if u.strip()]
        works = queues.catch_up(user) if urls else []
        seasons = queues.new_episodes(user) if urls else []
        if not works and not seasons:
            continue
        lines = [
            f"{w.first_release_date}  {w.title} ({w.get_kind_display()})" for w in works
        ]
        lines += [
            f"{s['date']:%Y-%m-%d}  {s['item'].title} "
            f"S{s['item'].season_number} E{', E'.join(map(str, s['episodes']))}"
            for s in seasons
        ]
        body = "\n".join(lines)
        send_user_notification(user, urls, "MediaLedger: catch up", body)
        sent += 1
    return sent
