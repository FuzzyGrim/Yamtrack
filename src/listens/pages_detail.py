"""History detail pages: one artist, album or song."""

from django.contrib.auth.decorators import login_required
from django.db.models import Count, Q
from django.db.models.functions import TruncDate
from django.shortcuts import get_object_or_404, redirect, render

from catalog.models import Kind, Work
from listens import links, stats
from listens.models import Artist, Listen, Note, Release, Take, Track
from listens.reactions import REACTIONS
from listens.views import _own
from relations.models import Relation

SESSION_SONGS = 5
TAKE_FIELD = {"artist": "artist", "album": "release", "song": "track"}


def _bars(rows):
    """Add pct (share of the busiest month) to month rows."""
    rows = list(rows)
    top = max((r["n"] for r in rows), default=1)
    return [{**r, "pct": max(4, round(100 * r["n"] / top))} for r in rows]


def _detail(request, subject, kind, qs, extra):
    """Context every detail page shares."""
    return {
        "subject": subject,
        "kind": kind,
        "total": qs.count(),
        "hours": stats.hours(qs),
        "span": stats.span(qs),
        "months": _bars(stats.per_month(qs)),
        "recent": qs.select_related("song")[:25],
        "take": Take.objects.filter(
            user=request.user, **{TAKE_FIELD[kind]: subject}
        ).first(),
        "section": "history",
        "tab": kind + "s",
        "reactions": REACTIONS,
        "star_choices": [f"{n / 2:.1f}" for n in range(1, 11)],
        **extra,
    }


@login_required
def artist_page(request, username, pk):
    """One artist: your take, top songs, albums, listening over time."""
    _own(request, username)
    artist = get_object_or_404(Artist, pk=pk, user=request.user)
    qs = Listen.objects.filter(user=request.user, deleted_at=None, song__artists=artist)
    cover = Release.objects.filter(artists=artist).values_list("id", flat=True)
    ctx = _detail(
        request,
        artist,
        "artist",
        qs,
        {
            "tracks": Track.objects.filter(user=request.user, artists=artist)
            .annotate(plays=Count("listens", filter=Q(listens__deleted_at=None)))
            .order_by("-plays", "title")[:15],
            "albums": Release.objects.filter(user=request.user, artists=artist)
            .annotate(
                plays=Count(
                    "tracks__listens", filter=Q(tracks__listens__deleted_at=None)
                )
            )
            .order_by("-plays", "title"),
            "notes": Note.objects.filter(
                user=request.user, track__artists=artist
            ).select_related("track")[:15],
            "links": links.for_artist(artist),
            "cover_id": cover.first(),
        },
    )
    return render(request, "listens/artist_page.html", ctx)


def _sessions(qs):
    """Return the days on which several songs of one album were played."""
    rows = (
        qs.annotate(day=TruncDate("listened_at"))
        .values("day")
        .annotate(songs=Count("song", distinct=True), n=Count("id"))
        .filter(songs__gte=SESSION_SONGS)
        .order_by("-day")
    )
    return list(rows[:12])


def _related_works(release):
    """Return the relations of the album's work page, if it has one."""
    work = release.work
    if work is None:
        return []
    rels = (
        Relation.objects.filter(Q(from_work=work) | Q(to_work=work))
        .exclude(status="rejected")
        .select_related("from_work", "to_work")
    )
    return [
        {
            "type": r.get_type_display(),
            "work": r.to_work if r.from_work_id == work.id else r.from_work,
        }
        for r in rels
    ]


@login_required
def album_page(request, username, pk):
    """One album: cover, track list with plays, your take, connections."""
    _own(request, username)
    release = get_object_or_404(Release, pk=pk, user=request.user)
    qs = Listen.objects.filter(
        user=request.user, deleted_at=None, song__release=release
    )
    ctx = _detail(
        request,
        release,
        "album",
        qs,
        {
            "tracks": release.tracks.annotate(
                plays=Count("listens", filter=Q(listens__deleted_at=None))
            ).order_by("-plays", "title"),
            "artists": release.artists.all(),
            "sessions": _sessions(qs),
            "related": _related_works(release),
            "links": links.for_release(release),
            "cover_id": release.pk,
            "notes": Note.objects.filter(
                user=request.user, track__release=release
            ).select_related("track")[:15],
        },
    )
    return render(request, "listens/album_page.html", ctx)


@login_required
def track_page(request, username, pk):
    """One song: plays over time, your notes and take, links."""
    _own(request, username)
    track = get_object_or_404(Track, pk=pk, user=request.user)
    qs = Listen.objects.filter(user=request.user, deleted_at=None, song=track)
    ctx = _detail(
        request,
        track,
        "song",
        qs,
        {
            "artists": track.artists.all(),
            "release": track.release,
            "notes": track.notes.filter(user=request.user)[:30],
            "links": links.for_track(track),
            "cover_id": track.release_id,
        },
    )
    return render(request, "listens/track_page.html", ctx)


@login_required
def album_work(request, username, pk):
    """Open the album's work page, making it first so other media can link to it."""
    _own(request, username)
    release = get_object_or_404(Release, pk=pk, user=request.user)
    if release.work is None:
        work = Work.objects.filter(kind=Kind.ALBUM, title__iexact=release.title).first()
        release.work = work or Work.objects.create(kind=Kind.ALBUM, title=release.title)
        release.save(update_fields=["work"])
    return redirect("ml_work", work_id=release.work_id)
