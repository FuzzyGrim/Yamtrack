"""A show's season and episode takes, with a season range such as S1 to S5."""

from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, render
from django.utils.translation import gettext
from django.views.decorators.http import require_http_methods

from app import formatters
from app.models import TV, Episode

LAST_SEASON = 10_000


def _season(text, fallback):
    return int(text) if text.isdecimal() else fallback


def _apply(request, tv):
    """Give one rating and comment to the tracked seasons of a from-to range.

    A blank field is left as it is. Returns the sentence shown under the form.
    """
    first = request.POST.get("from", "")
    last = request.POST.get("to", "")
    if not (first.isdecimal() and last.isdecimal()) or int(first) > int(last):
        return gettext("Give the first and the last season.")
    raw = request.POST.get("score", "").strip()
    notes = request.POST.get("notes", "").strip()
    score = formatters.typed_score(raw, request.user.rating_scale) if raw else None
    if raw and score is None:
        return gettext("That rating is not on your scale.")
    if score is None and not notes:
        return gettext("Give a rating or a comment.")
    seasons = tv.seasons.filter(
        item__season_number__range=(int(first), int(last))
    ).select_related("item")
    for season in seasons:
        if score is not None:
            season.score = score
        if notes:
            season.notes = notes
        season.save()
    return gettext("Saved to %(count)s of your seasons.") % {"count": len(seasons)}


@login_required
@require_http_methods(["GET", "POST"])
def panel(request, tv_id):
    """Show the panel; a POST changes what this show lists, or rates a range."""
    tv = get_object_or_404(TV, pk=tv_id, user=request.user)
    applied = None
    if request.method == "POST" and request.POST.get("action") == "apply":
        applied = _apply(request, tv)
    elif request.method == "POST":
        mode = request.POST.get("mode", "")
        if mode in TV.Commentary.values:
            TV.objects.filter(pk=tv.pk).update(commentary_view=mode)
            tv.commentary_view = mode
    params = request.POST if request.method == "POST" else request.GET
    first = _season(params.get("from", ""), 0)
    last = _season(params.get("to", ""), LAST_SEASON)

    rows = []
    if tv.commentary_view:
        seasons = tv.seasons.filter(
            item__season_number__gte=first, item__season_number__lte=last
        )
        episodes = {}
        if tv.commentary_view == TV.Commentary.EPISODE:
            for episode in (
                Episode.objects.filter(related_season__in=seasons)
                .exclude(notes="", score=None)
                .select_related("item")
                .order_by("item__episode_number", "end_date")
            ):
                episodes.setdefault(episode.related_season_id, []).append(episode)
        for season in seasons.select_related("item").order_by("item__season_number"):
            takes = episodes.get(season.id, [])
            if season.notes or season.score is not None or takes:
                rows.append({"season": season, "episodes": takes})

    return render(
        request,
        "app/components/show_commentary.html",
        {
            "tv": tv,
            "rows": rows,
            "modes": TV.Commentary.choices,
            "first": params.get("from", ""),
            "last": params.get("to", ""),
            "applied": applied,
        },
    )
