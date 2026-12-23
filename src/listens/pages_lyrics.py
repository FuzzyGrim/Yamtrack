"""Pick up to four lyric lines of a song and download them as a share card."""

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render

from app import share_card
from listens import covers, lyrics
from listens.models import Track
from listens.views import _own

DOWN = "Navidrome did not answer. Try again later."
NONE = "No lyrics found for this song."


def _track(request, username, pk):
    """Return your song; the feature only exists with Navidrome set up."""
    _own(request, username)
    if not covers.configured():
        raise Http404
    return get_object_or_404(
        Track.objects.select_related("release"), pk=pk, user=request.user
    )


def _lines(track):
    """Return (lines, problem message)."""
    try:
        lines = lyrics.fetch(track)
    except lyrics.UnreachableError:
        return [], DOWN
    return lines, "" if lines else NONE


@login_required
def lyrics_page(request, username, pk):
    """Show the lyrics with a box per line."""
    track = _track(request, username, pk)
    lines, problem = _lines(track)
    return render(
        request,
        "listens/lyrics.html",
        {
            "subject": track,
            "lines": lines,
            "problem": problem,
            "max": lyrics.MAX_PICK,
            "has_comment": bool(lyrics.commentary(request.user, track)),
            "section": "history",
            "tab": "songs",
        },
    )


@login_required
def lyrics_card(request, username, pk):
    """Draw the picked lines as a 9:16 PNG."""
    track = _track(request, username, pk)
    lines, problem = _lines(track)
    picked = set(request.GET.getlist("line"))
    wanted = [line for i, line in enumerate(lines) if str(i) in picked]
    comment = ""
    if request.GET.get("mode") == "commentary":
        comment = lyrics.commentary(request.user, track)
        if not comment:
            problem = problem or "You have written nothing about this song yet."
    if not problem and not 1 <= len(picked) <= lyrics.MAX_PICK:
        problem = f"Pick 1 to {lyrics.MAX_PICK} lines."
    if not problem and len(wanted) != len(picked):
        problem = "Those lines are no longer in the lyrics. Pick again."
    if problem:
        if problem not in (DOWN, NONE):  # the page shows those itself
            messages.error(request, problem)
        return redirect("ml_lyrics", username=username, pk=pk)
    media, cover = lyrics.card(track, wanted, comment)
    return share_card.response(request, media, cover, story=True)
