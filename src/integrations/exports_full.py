"""Everything one user has, as a zip of CSVs, one file per table.

Catalog rows the user's data points at come along, so the ids resolve. Keys,
tokens and settings are not part of it.
"""

import csv
import io
import json
import zipfile

from django.db.models import Q

from app.models import (
    AnimeLink,
    GameRecord,
    Item,
    MediaTypes,
)
from catalog.models import Edition, ExternalId, Part, Work
from gameplay.models import Achievement, GameIdentity, PlayMode, RankSnapshot, Run
from ledger.jsonl_export import CHUNK
from ledger.models import Experience, Opinion, Plan, Progress
from listens.models import Artist, Listen, ListenSource, Note, Release, Take, Track
from lists.models import CustomList, CustomListItem
from ownership.models import Availability, Entitlement, Possession
from social.models import (
    Comment,
    EntryShare,
    FriendGroup,
    ListShare,
    PlanItem,
    PlanMember,
    PlanRsvp,
    PlanVote,
    SharedPlan,
)
from sports.models import Attendance, Event, Follow


def _querysets(user):
    """Return (file name, queryset) of every table holding the user's data."""
    from django.apps import apps  # noqa: PLC0415

    for media_type in MediaTypes.values:
        model = apps.get_model("app", media_type)
        owner = "related_season__user" if media_type == "episode" else "user"
        yield f"tracked_{media_type}", model.objects.filter(**{owner: user})
    for model in (
        GameRecord,
        AnimeLink,
        Experience,
        Opinion,
        Progress,
        Plan,
        Possession,
        Entitlement,
        Availability,
        Listen,
        Artist,
        Release,
        Track,
        Take,
        Note,
        PlayMode,
        Run,
        GameIdentity,
        Achievement,
        Attendance,
        Follow,
        PlanRsvp,
        PlanVote,
        PlanMember,
        EntryShare,
    ):
        yield model._meta.db_table, model.objects.filter(user=user)
    # many-to-many rows are not columns of either side
    for through, owner in (
        (Release.artists.through, "release__user"),
        (Track.artists.through, "track__user"),
        (CustomList.collaborators.through, "customlist__owner"),
        (FriendGroup.members.through, "friendgroup__owner"),
    ):
        yield through._meta.db_table, through.objects.filter(**{owner: user})
    yield "listens_listensource", ListenSource.objects.filter(listen__user=user)
    yield "gameplay_ranksnapshot", RankSnapshot.objects.filter(identity__user=user)
    yield "sports_event", Event.objects.filter(attendances__user=user)
    yield "social_comment", Comment.objects.filter(author=user)
    yield "social_friendgroup", FriendGroup.objects.filter(owner=user)
    yield "social_listshare", ListShare.objects.filter(custom_list__owner=user)
    yield "social_sharedplan", SharedPlan.objects.filter(owner=user)
    yield (
        "social_planitem",
        PlanItem.objects.filter(Q(added_by=user) | Q(plan__owner=user)),
    )
    yield "lists_customlist", CustomList.objects.filter(owner=user)
    yield (
        "lists_customlistitem",
        CustomListItem.objects.filter(custom_list__owner=user),
    )


def _cell(value):
    return json.dumps(value) if isinstance(value, dict | list) else value


def _write(archive, name, queryset, seen=None):
    """Write one table; collect the work and item ids its rows point at."""
    columns = [f.attname for f in queryset.model._meta.concrete_fields]
    rows = queryset.order_by("pk").values_list(*columns)
    with (
        archive.open(f"{name}.csv", "w") as raw,
        io.TextIOWrapper(raw, encoding="utf-8", newline="") as out,
    ):
        writer = csv.writer(out)
        writer.writerow(columns)
        for row in rows.iterator(chunk_size=1000):
            writer.writerow([_cell(v) for v in row])
            if seen is None:
                continue
            for column, value in zip(columns, row, strict=True):
                if column in seen and value is not None:
                    seen[column].add(value)


def _write_in(archive, name, model, field, ids):
    """Write the catalog rows whose field is in ids, a chunk at a time."""
    ids = sorted(ids)
    columns = [f.attname for f in model._meta.concrete_fields]
    with (
        archive.open(f"{name}.csv", "w") as raw,
        io.TextIOWrapper(raw, encoding="utf-8", newline="") as out,
    ):
        writer = csv.writer(out)
        writer.writerow(columns)
        for start in range(0, len(ids), CHUNK):
            rows = model.objects.filter(**{f"{field}__in": ids[start : start + CHUNK]})
            for row in rows.order_by("pk").values_list(*columns):
                writer.writerow([_cell(v) for v in row])


def full_zip(user):
    """Return the zip as bytes."""
    # ponytail: built in memory; stream it if libraries outgrow a request
    buffer = io.BytesIO()
    seen = {"work_id": set(), "item_id": set()}
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, queryset in _querysets(user):
            _write(archive, name, queryset, seen)
        _write_in(archive, "catalog_work", Work, "pk", seen["work_id"])
        works = sorted(seen["work_id"])
        for start in range(0, len(works), CHUNK):
            linked = Work.objects.filter(
                pk__in=works[start : start + CHUNK], item__isnull=False
            )
            seen["item_id"].update(linked.values_list("item_id", flat=True))
        _write_in(archive, "catalog_externalid", ExternalId, "work_id", seen["work_id"])
        _write_in(archive, "catalog_edition", Edition, "work_id", seen["work_id"])
        _write_in(archive, "catalog_part", Part, "work_id", seen["work_id"])
        _write_in(archive, "app_item", Item, "pk", seen["item_id"])
    return buffer.getvalue()
