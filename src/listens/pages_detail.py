"""History detail pages: one artist, album or song."""

from django.contrib import messages
from django.contrib.auth.decorators import login_not_required, login_required
from django.db.models import Count, Q
from django.db.models.functions import TruncDate
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from catalog.models import Kind, Work
from listens import covers, links, reader, stats
from listens.models import Artist, Listen, Note, Release, Take, Track
from listens.reactions import REACTIONS
from listens.views import _own
from lists.models import CustomList, ListSong
from relations.models import Relation
from relations.sources import link

SESSION_SONGS = 5
TAKE_FIELD = {"artist": "artist", "album": "release", "song": "track"}


def _bars(rows):
    """Add pct (share of the busiest month) to month rows."""
    rows = list(rows)
    top = max((r["n"] for r in rows), default=1)
    return [{**r, "pct": max(4, round(100 * r["n"] / top))} for r in rows]


def _detail(page, subject, kind, qs, extra):
    """Context every detail page shares."""
    owner = page["owner"]
    return {
        **page,
        "subject": subject,
        "kind": kind,
        "total": qs.count(),
        "hours": stats.hours(qs),
        "span": stats.span(qs),
        "months": _bars(stats.per_month(qs)),
        "recent": qs.select_related("song")[:25],
        "take": reader.words(
            page, Take.objects.filter(user=owner, **{TAKE_FIELD[kind]: subject})
        ).first(),
        "section": "history",
        "tab": kind + "s",
        "reactions": REACTIONS,
        **extra,
    }


@login_not_required
def artist_page(request, username, pk):
    """One artist: your take, top songs, albums, listening over time."""
    page = reader.context(request, username)
    owner = page["owner"]
    artist = get_object_or_404(Artist, pk=pk, user=owner)
    qs = reader.listens(
        request,
        page,
        Listen.objects.filter(user=owner, deleted_at=None, song__artists=artist),
    )
    cover = (
        Release.objects.filter(artists=artist)
        .order_by("-cover_url", "pk")
        .values_list("id", flat=True)
    )
    ctx = _detail(
        page,
        artist,
        "artist",
        qs,
        {
            "tracks": Track.objects.filter(user=owner, artists=artist)
            .exclude(release__work_id__in=reader.hidden(request, page))
            .annotate(plays=Count("listens", filter=Q(listens__deleted_at=None)))
            .order_by("-plays", "title")[:15],
            "albums": Release.objects.filter(user=owner, artists=artist)
            .exclude(work_id__in=reader.hidden(request, page))
            .annotate(
                plays=Count(
                    "tracks__listens", filter=Q(tracks__listens__deleted_at=None)
                )
            )
            .order_by("-plays", "title"),
            "notes": reader.words(
                page, Note.objects.filter(user=owner, track__artists=artist)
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


@login_not_required
def album_page(request, username, pk):
    """One album: cover, track list with plays, your take, connections."""
    page = reader.context(request, username)
    owner = page["owner"]
    release = get_object_or_404(Release, pk=pk, user=owner)
    reader.not_hidden(request, page, release)
    qs = Listen.objects.filter(user=owner, deleted_at=None, song__release=release)
    ctx = _detail(
        page,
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
            "notes": reader.words(
                page, Note.objects.filter(user=owner, track__release=release)
            ).select_related("track")[:15],
        },
    )
    return render(request, "listens/album_page.html", ctx)


@login_not_required
def track_page(request, username, pk):
    """One song: plays over time, your notes and take, links."""
    page = reader.context(request, username)
    owner = page["owner"]
    track = get_object_or_404(Track, pk=pk, user=owner)
    reader.not_hidden(request, page, track.release)
    qs = Listen.objects.filter(user=owner, deleted_at=None, song=track)
    ctx = _detail(
        page,
        track,
        "song",
        qs,
        {
            "artists": track.artists.all(),
            "release": track.release,
            "notes": reader.words(page, track.notes.filter(user=owner))[:30],
            "links": links.for_track(track),
            "lyrics": covers.configured(),
            "cover_id": track.release_id,
            "playlists": CustomList.objects.get_user_lists(owner).filter(
                kind=CustomList.Kind.MUSIC
            ),
            "on_lists": set(
                ListSong.objects.filter(track=track).values_list(
                    "custom_list_id", flat=True
                )
            ),
        },
    )
    return render(request, "listens/track_page.html", ctx)


def _album_work(release):
    """Return the album's work page, making it first so other media can link to it."""
    if release.work is None:
        work = Work.objects.filter(kind=Kind.ALBUM, title__iexact=release.title).first()
        release.work = work or Work.objects.create(kind=Kind.ALBUM, title=release.title)
        release.save(update_fields=["work"])
    return release.work


@login_required
def album_work(request, username, pk):
    """Open the album's work page, making it first so other media can link to it."""
    _own(request, username)
    release = get_object_or_404(Release, pk=pk, user=request.user)
    _album_work(release)
    return redirect("ml_work", work_id=release.work_id)


@login_required
@require_POST
def album_soundtrack_of(request, username, pk):
    """Link this album as the soundtrack of the work named in the form."""
    _own(request, username)
    release = get_object_or_404(Release, pk=pk, user=request.user)
    title = request.POST.get("source", "").strip()
    found = Work.objects.exclude(kind=Kind.ALBUM).filter(title__icontains=title)
    exact = found.filter(title__iexact=title).first()
    source = exact or found.order_by("title").first()
    if not title or source is None:
        messages.error(request, "No game, film, show or anime with that title.")
        return redirect("ml_album_page", username=username, pk=pk)
    link(source, _album_work(release), Relation.Type.SOUNDTRACK)
    messages.success(request, f"Linked as the soundtrack of {source.title}.")
    return redirect("ml_album_page", username=username, pk=pk)
