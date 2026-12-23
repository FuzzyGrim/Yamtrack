"""Rewind and taste profile pages."""

from django.contrib.auth.decorators import login_required
from django.http import Http404
from django.shortcuts import render
from django.utils import timezone

from ledger import insight


@login_required
def rewind(request, year=None):
    """Show a year across every medium; ?download saves it as one static page."""
    year = year or timezone.localdate().year
    if not 1 <= year < 9999:  # noqa: PLR2004
        raise Http404
    asked = request.GET.get("month", "")
    month = int(asked) if asked.isdecimal() and 1 <= int(asked) <= 12 else None  # noqa: PLR2004
    data = insight.rewind(request.user, year, month)
    context = {
        "year": year,
        "month": month,
        "month_numbers": range(1, 13),
        "label": f"{year}-{month:02d}" if month else str(year),
        "data": data,
        "previous": year - 1,
        "next": year + 1,
    }
    if data and ("download" in request.GET or "image" in request.GET):
        # No request: the file must carry no menu, links or token of the session.
        shown = {**context, "user": request.user}  # for the rating scale
        image = "image" in request.GET
        response = render(
            None,
            "ledger/rewind.svg" if image else "ledger/rewind_share.html",
            shown,
            content_type="image/svg+xml" if image else None,
        )
        suffix = "svg" if image else "html"
        response["Content-Disposition"] = (
            f'attachment; filename="rewind-{context["label"]}.{suffix}"'
        )
        return response
    return render(request, "ledger/rewind.html", context)


@login_required
def taste(request):
    """Show what you rate highest."""
    return render(request, "ledger/taste.html", {"groups": insight.taste(request.user)})
