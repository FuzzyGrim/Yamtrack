"""Music pages: overview, artist, rewind, import, and the Homepage summary."""

from datetime import timedelta
from urllib.parse import quote

from django.contrib import messages
from django.contrib.auth.decorators import login_not_required, login_required
from django.http import Http404, JsonResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from app.models import Game
from catalog.normalize import fold_text
from listens import entities, stats
from listens.api import _user
from listens.importers import ADAPTERS, import_file
from listens.ingest import record
from listens.models import Artist, Track
from listens.reactions import REACTIONS
from ownership.models import Entitlement


@login_required
def legacy_music(request):
    """Send the old /ml/music/ address to the new one."""
    return redirect("ml_music", username=request.user.username)


def _bars(rows):
    """Add pct, the share of the largest count, to each top-list row."""
    rows = list(rows)
    top = max((r["n"] for r in rows), default=1)
    return [{**r, "pct": round(100 * r["n"] / top)} for r in rows]


def _own(request, username):
    """Music is private: only the signed-in user's own page exists."""
    if username.lower() != request.user.username.lower():
        raise Http404


@login_required
def music(request, username):
    """Recent listens and the top lists for a period."""
    _own(request, username)
    period = request.GET.get("period", "month")
    qs = stats.listens(request.user, stats.since_period(period))
    context = {
        "period": period,
        "periods": [
            ("week", "Last 7 days"),
            ("month", "Last 30 days"),
            ("year", "Last 365 days"),
            ("all", "All time"),
        ],
        "tiles": [
            (qs.count(), "Listens"),
            (stats.hours(qs), "Hours"),
            (qs.values("artist").distinct().count(), "Artists"),
            (qs.values("name_key").distinct().count(), "Tracks"),
        ],
        "artists": _bars(stats.top_artists(qs)),
        "tracks": _bars(stats.top_tracks(qs)),
        "releases": _bars(stats.top_releases(qs)),
        "recent": stats.listens(request.user)[:30],
        "reactions": REACTIONS,
        "section": "history",
        "tab": "overview",
        "years": sorted(
            {m["month"].year for m in stats.per_month(stats.listens(request.user))},
            reverse=True,
        ),
    }
    return render(request, "listens/music.html", context)


@login_required
def artist(request, username):
    """Old artist address (?name=): send it to the artist's own page."""
    _own(request, username)
    name = request.GET.get("name", "")
    found = Artist.objects.filter(user=request.user, key=fold_text(name)).first()
    if found is None:
        song = Track.objects.filter(user=request.user, artist_text__iexact=name).first()
        found = song.artists.first() if song else None
    if found is None:  # a joined credit such as "A; B": use its first artist
        first = entities.split_artists(name)[:1]
        found = Artist.objects.filter(
            user=request.user, key=fold_text(first[0]) if first else ""
        ).first()
    if found is None:  # unknown name: search the artists list rather than an error
        url = reverse("ml_artists", args=[request.user.username])
        return redirect(f"{url}?q={quote(name)}")
    return redirect("ml_artist_page", username=request.user.username, pk=found.pk)


@login_required
def rewind(request, username, year):
    """Show a year of listening."""
    _own(request, username)
    start, end = stats.year_range(year)
    qs = stats.listens(request.user, start, end)
    if not qs.exists():
        raise Http404
    context = {
        "year": year,
        "total": qs.count(),
        "hours": stats.hours(qs),
        "artists": stats.top_artists(qs, 10),
        "tracks": stats.top_tracks(qs, 10),
        "releases": stats.top_releases(qs, 10),
        "months": stats.per_month(qs),
        "distinct_artists": qs.values("artist").distinct().count(),
    }
    return render(request, "listens/rewind.html", context)


@login_required
@require_http_methods(["GET", "POST"])
def import_music(request, username):
    """Upload ListenBrainz, Spotify, Last.fm or Koito history."""
    _own(request, username)
    if request.method == "POST":
        upload = request.FILES.get("file")
        if not upload:
            messages.error(request, "Choose a file.")
        else:
            try:
                counts = import_file(request.user, upload.name, upload.read())
            except (ValueError, KeyError, TypeError, OSError) as e:
                messages.error(request, f"Import stopped: {e}. Repeating it is safe.")
            else:
                messages.success(request, f"Imported: {counts}")
        return redirect("ml_import_music", username=request.user.username)
    return render(
        request,
        "listens/import_music.html",
        {"adapters": ADAPTERS, "section": "import"},
    )


@login_required
@require_POST
def add_listen(request, username):
    """Add one listen by hand: artist and track, optional album, time and length."""
    _own(request, username)
    post = request.POST
    artist, track = post.get("artist", "").strip(), post.get("track", "").strip()
    when = parse_datetime(post.get("listened_at", "")) or timezone.now()
    if timezone.is_naive(when):
        when = timezone.make_aware(when)
    if not artist or not track or when > timezone.now() + timedelta(days=1):
        messages.error(
            request, "Give an artist and a track, and a time that is not in the future."
        )
    else:
        minutes = post.get("minutes", "").strip()
        ms = (
            int(float(minutes) * 60000)
            if minutes.replace(".", "", 1).isdigit()
            else None
        )
        _, created = record(
            request.user,
            "manual",
            f"{when.timestamp():.0f}:{artist.lower()}:{track.lower()}"[:200],
            when,
            artist=artist[:500],
            track=track[:500],
            release=post.get("release", "").strip()[:500],
            track_ms=ms,
            client="manual",
        )
        messages.success(
            request, "Listen added." if created else "Already in your history."
        )
    return (
        redirect(request.POST.get("next") or "ml_music", username=request.user.username)
        if False
        else redirect("ml_music", username=request.user.username)
    )


@login_not_required
@require_GET
def homepage_summary(request):
    """Flat JSON for a Homepage customapi widget. Auth: Authorization: Token ..."""
    user = _user(request)
    if user is None:
        return JsonResponse({"error": "Invalid token"}, status=401)
    now = timezone.now()
    today = now.replace(hour=0, minute=0, second=0, microsecond=0)
    month = stats.listens(user, today.replace(day=1))
    last = stats.listens(user).first()
    top = stats.top_artists(month, 1)
    games = Game.objects.filter(user=user)
    return JsonResponse(
        {
            "listens_total": stats.listens(user).count(),
            "listens_today": stats.listens(user, today).count(),
            "listens_month": month.count(),
            "hours_month": stats.hours(month),
            "top_artist_month": top[0]["artist"] if top else "",
            "last_listen": f"{last.artist} - {last.track}" if last else "",
            "games_backlog": games.filter(status="Backlog").count(),
            "games_wishlist": games.filter(status="Wishlist").count(),
            "games_playing": games.filter(status="In progress").count(),
            "games_owned": Entitlement.objects.filter(user=user)
            .values("work")
            .distinct()
            .count(),
        }
    )
