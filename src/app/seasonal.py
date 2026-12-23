"""Seasonal anime chart with add buttons (MyAnimeList data)."""

import requests
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import Http404
from django.shortcuts import render
from django.utils import timezone
from django.utils.translation import gettext as _
from django.views.decorators.http import require_safe

from app import helpers
from app.providers import mal, services

FIRST_YEAR, LAST_YEAR = 1960, 2100


def _step(year, index, delta):
    year, index = divmod(year * 4 + index + delta, 4)
    return year, mal.SEASONS[index]


@login_required
@require_safe
def chart(request, year=None, season=None):
    """List one season's anime, the current one by default."""
    if year is None:
        today = timezone.localdate()
        year, season = today.year, mal.SEASONS[(today.month - 1) // 3]
    if season not in mal.SEASONS or not FIRST_YEAR <= year <= LAST_YEAR:
        raise Http404
    try:
        rows = mal.season(
            year, season, show_adult_titles=request.user.show_adult_titles
        )
    except (services.ProviderAPIError, requests.RequestException):
        messages.error(request, _("MyAnimeList could not be reached. Try again soon."))
        rows = []
    index = mal.SEASONS.index(season)
    return render(
        request,
        "app/seasonal.html",
        {
            "results": helpers.enrich_items_with_user_data(request, rows, "season"),
            "year": year,
            "season": season.title(),
            "previous": _step(year, index, -1),
            "next": _step(year, index, 1),
        },
    )
