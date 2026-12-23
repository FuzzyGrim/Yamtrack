"""Extra blocks of a title page: same story, soundtrack and play listens, ratings."""

from datetime import timedelta

from django.apps import apps
from django.db.models import Q
from django.urls import reverse

from app import overview, title_notes
from app.models import Attachment, Episode, Game, MediaTypes, TitleNote, ViewPrefs
from listens.stats import listens, top_tracks
from relations.models import Relation
from social import privacy

SAME_STORY = ("adaptation", "alternative", "summary", "tie_in", "soundtrack")
SESSION_MAX = timedelta(hours=24)
# ponytail: newest 200 timed sessions; a window table join if anyone logs more
SESSIONS = 200
CURVE_W, CURVE_H = 600, 120
TOP = 10


def entry_visible(owner, viewer, item, field="entry"):
    """Return True when this viewer may see the owner's entry for the item."""
    if viewer is not None and viewer.is_authenticated and viewer.pk == owner.pk:
        return True
    if owner.profile_private:
        return False
    section = "game" if item.media_type == MediaTypes.GAME.value else "media"
    if not privacy.publishes(owner, section, viewer):
        return False
    if (
        section == "game"
        and Game.objects.filter(user=owner, item=item, hidden=True).exists()
    ):
        return False
    hidden = privacy.hidden_works(owner, viewer, field)
    work = getattr(item, "work", None)
    return not (work and work.pk in hidden)


def _heard(owner, viewer, q):
    return privacy.public_listens(owner, viewer, listens(owner).filter(q))


def _album_q(album):
    return Q(song__release__work=album) | Q(release__iexact=album.title)


def _url(owner, own, work):
    if own:
        return reverse("ml_work", args=[work.pk])
    item = work.item
    if item is None:
        return ""
    model = apps.get_model("app", item.media_type)
    if item.media_type == MediaTypes.EPISODE.value or not (
        model.objects.filter(user=owner, item=item).exists()
    ):
        return ""
    return reverse("public_title", args=[owner.username, item.pk])


def same_story(owner, viewer, work):
    """Return the other tellings of a work: adaptation, soundtrack and so on."""
    own = viewer.is_authenticated and viewer.pk == owner.pk
    hidden = privacy.hidden_works(owner, viewer)
    edges = (
        Relation.objects.filter(Q(from_work=work) | Q(to_work=work))
        .filter(type__in=SAME_STORY)
        .exclude(status="rejected")
        .select_related("from_work__item", "to_work__item")
    )
    found = {}
    for edge in edges:
        other = edge.to_work if edge.from_work_id == work.pk else edge.from_work
        if other.pk in hidden or (
            other.kind == "game" and not privacy.publishes(owner, "game", viewer)
        ):
            continue
        soundtrack = edge.type == "soundtrack" and other.kind == "album"
        label = "Soundtrack" if soundtrack else other.get_kind_display()
        if other.item and other.item.media_type in ("anime", "manga"):
            label = other.item.media_type.title()
        row = {"work": other, "label": label, "url": _url(owner, own, other)}
        if soundtrack and privacy.publishes(owner, "music", viewer):
            heard = _heard(owner, viewer, _album_q(other))
            row["listens"] = heard.count()
            row["tracks"] = top_tracks(heard, 3)
        found[other.pk] = row
    return sorted(found.values(), key=lambda r: (r["label"], r["work"].title))


def while_playing(owner, viewer, item, work):
    """Return what was heard during timed sessions, else on the days played."""
    for key in ("game", "music", "dates"):
        if not privacy.publishes(owner, key, viewer):
            return None
    sessions = [
        (start, end)
        for start, end in work.experiences.filter(
            user=owner,
            revoked_at=None,
            started_at__isnull=False,
            ended_at__isnull=False,
        ).values_list("started_at", "ended_at")[:SESSIONS]
        if timedelta(0) < end - start <= SESSION_MAX
    ]
    if sessions:
        label, q = "Heard while playing", Q(pk__in=[])
        for start, end in sessions:
            q |= Q(listened_at__gte=start, listened_at__lt=end)
    else:
        ids = list(
            Game.objects.filter(user=owner, item=item).values_list("id", flat=True)
        )
        days = {day for day, _pk, _m in overview.play_log(owner, ids=ids)}
        if not days:
            return None
        label, q = "Heard on the days played", Q(listened_at__date__in=days)
    heard = _heard(owner, viewer, q)
    count = heard.count()
    if not count:
        return None
    return {"label": label, "count": count, "tracks": top_tracks(heard, TOP)}


def episode_ratings(owner, item):
    """Return the heat map and curve of a show's or season's episode ratings."""
    rows = Episode.objects.filter(
        related_season__user=owner,
        item__media_id=item.media_id,
        item__source=item.source,
        score__isnull=False,
    )
    if item.media_type == MediaTypes.SEASON.value:
        rows = rows.filter(item__season_number=item.season_number)
    scores = {}
    # later watches overwrite earlier ones, so a rewatch rating wins
    for season, number, score in rows.order_by("end_date", "created_at").values_list(
        "item__season_number", "item__episode_number", "score"
    ):
        scores[season, number] = float(score)
    if not scores:
        return None
    width = max(number for _s, number in scores)
    heat = []
    for season in sorted({s for s, _n in scores}):
        mine = [v for (s, _n), v in scores.items() if s == season]
        heat.append(
            {
                "season": season,
                "average": round(sum(mine) / len(mine), 1),
                "cells": [
                    {
                        "number": n,
                        "score": scores.get((season, n)),
                        "hue": round(scores.get((season, n), 0) * 12),
                    }
                    for n in range(1, width + 1)
                ],
            }
        )
    keys = sorted(scores)
    curve = None
    if len(keys) > 1:
        step = CURVE_W / (len(keys) - 1)
        points, marks, last = [], [], None
        for i, key in enumerate(keys):
            x = round(i * step, 1)
            points.append(f"{x},{round(CURVE_H - scores[key] * CURVE_H / 10, 1)}")
            if key[0] != last:
                marks.append({"x": x, "season": key[0]})
                last = key[0]
        curve = {"points": " ".join(points), "marks": marks}
    return {"heat": heat, "curve": curve, "numbers": range(1, width + 1)}


def context(owner, viewer, item):
    """Everything the title-page component shows, filtered for this viewer."""
    if not entry_visible(owner, viewer, item):
        return {}
    own = viewer.is_authenticated and viewer.pk == owner.pk
    work = getattr(item, "work", None)
    data = {"item": item, "owner": owner, "own": own}
    if work:
        data["story"] = same_story(owner, viewer, work)
        if item.media_type == MediaTypes.GAME.value:
            data["playing"] = while_playing(owner, viewer, item, work)
        if own:
            data["credits"] = work.credits.all()
    if own and item.media_type != MediaTypes.EPISODE.value:
        model = apps.get_model("app", item.media_type)
        if model.objects.filter(user=owner, item=item).exists():
            data["note"] = TitleNote.objects.filter(
                user=owner, item=item
            ).first() or TitleNote(item=item)
            data["prefs"] = title_notes.prefs(owner)
            data["paces"] = TitleNote.PACES
            data["languages"] = ViewPrefs.LANGUAGES
    if (
        item.media_type in ("tv", "season")
        and privacy.publishes(owner, "ratings", viewer)
        and entry_visible(owner, viewer, item, "rating")
    ):
        data["ratings"] = episode_ratings(owner, item)
    if (own or privacy.publishes(owner, "notes", viewer)) and entry_visible(
        owner, viewer, item, "review"
    ):
        data["attachments"] = Attachment.objects.filter(user=owner, item=item).defer(
            "image"
        )
    return data


def source_of(entry, field):
    """Return "live", "import", "manual" or "" for the number now in a field."""
    if field == "progress" and entry.item.media_type in ("tv", "season"):
        lookup = (
            "related_season__related_tv"
            if entry.item.media_type == "tv"
            else "related_season"
        )
        ids = Episode.objects.filter(**{lookup: entry}).values_list("id", flat=True)
        row = Episode.history.filter(id__in=list(ids)).order_by("-history_date").first()
    else:
        row, previous = None, object()
        for record in entry.history.order_by("history_date", "history_id"):
            value = getattr(record, field, None)
            if value != previous:
                row = record
            previous = value
    if row is None:
        return ""
    if row.history_change_reason in (overview.IMPORTED, overview.LIVE):
        return row.history_change_reason
    return "manual" if row.history_user_id else ""
