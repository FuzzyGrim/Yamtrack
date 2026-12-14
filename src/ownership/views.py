"""Pages and forms for ownership: store imports and physical media."""

import io
from decimal import Decimal, InvalidOperation

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_http_methods, require_POST

from catalog.models import Work
from ownership import heroic, importers
from ownership.models import Possession

importers.register("heroic", heroic.parse_heroic)


@login_required
@require_http_methods(["GET", "POST"])
def import_library(request):
    """Upload a store export and record what it says you own."""
    if request.method == "POST":
        upload = request.FILES.get("file")
        parser = importers.PARSERS.get(request.POST.get("format", ""))
        if request.POST.get("format") == "legendary-live":
            parser, upload = (lambda _text: heroic.run_legendary()), io.BytesIO(b"")
        if not upload or not parser:
            messages.error(request, "Choose a format and a file.")
            return redirect("ml_import_library")
        try:
            text = upload.read().decode("utf-8-sig")
            rows = parser(text)
            counts = importers.apply(
                request.user,
                rows,
                f"import:{request.POST['format']}",
                request.POST.get("status", "Backlog"),
            )
        except (ValueError, KeyError, TypeError, UnicodeDecodeError) as e:
            messages.error(request, f"Import failed, nothing was changed: {e}")
        else:
            messages.success(request, f"Imported: {counts}")
        return redirect("ml_import_library")
    return render(
        request,
        "ledger/import_library.html",
        {"formats": [*sorted(importers.PARSERS), "legendary-live"]},
    )


@login_required
@require_POST
def add_possession(request, work_id):
    """Record a physical copy of a work."""
    work = get_object_or_404(Work, pk=work_id)
    try:
        price = Decimal(request.POST["price"]) if request.POST.get("price") else None
    except InvalidOperation:
        messages.error(request, "Price must be a number.")
        return redirect("ml_work", work_id=work.id)
    form = request.POST.get("form", "").strip()
    if not form:
        messages.error(request, "Say what form it is (disc, cartridge, book...).")
        return redirect("ml_work", work_id=work.id)
    Possession.objects.create(
        user=request.user,
        work=work,
        form=form[:40],
        location=request.POST.get("location", "")[:120],
        condition=request.POST.get("condition", "")[:40],
        barcode=request.POST.get("barcode", "")[:40],
        price=price,
        currency=request.POST.get("currency", "")[:3].upper(),
    )
    return redirect("ml_work", work_id=work.id)
