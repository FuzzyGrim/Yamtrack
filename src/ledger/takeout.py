"""Google Takeout watch-history.json: each YouTube watch becomes a diary entry."""

import json

from django.db import transaction
from django.utils.dateparse import parse_datetime

from ledger import video
from ledger.models import Experience, Progress


def import_history(user, raw):
    """Log every YouTube watch once; return how many entries were new."""
    try:
        rows = json.loads(raw)
    except ValueError as e:
        msg = "Not a JSON file"
        raise video.VideoError(msg) from e
    if not isinstance(rows, list):
        msg = "Not a watch history file"
        raise video.VideoError(msg)
    seen = set(
        Experience.objects.filter(user=user, source="takeout").values_list(
            "source_ref", flat=True
        )
    )
    works = {}
    added = 0
    with transaction.atomic():
        for row in rows:
            try:
                vid = video.video_id(row["titleUrl"])
                when = parse_datetime(row["time"])
            except (KeyError, TypeError, AttributeError, ValueError):
                continue  # ads, removed videos and other products
            except video.VideoError:
                continue
            ref = f"{vid}:{row['time']}"[:120]
            if when is None or ref in seen:
                continue
            seen.add(ref)
            if vid not in works:
                works[vid] = video.work_from_history(vid, row)
                Progress.objects.get_or_create(
                    user=user,
                    work=works[vid],
                    mode="default",
                    defaults={"status": "Completed"},
                )
            Experience.objects.create(
                user=user,
                work=works[vid],
                started_at=when,
                ended_at=when,
                source="takeout",
                source_ref=ref,
            )
            added += 1
    return added
