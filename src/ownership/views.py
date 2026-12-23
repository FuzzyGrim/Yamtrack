"""Pages and forms for ownership: store imports and physical media."""

import io
from datetime import date
from decimal import Decimal, InvalidOperation

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Count
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_http_methods, require_POST

from catalog.models import Work
from ownership import addons, heroic, importers, mirrors, spending, tasks
from ownership.models import Availability, Entitlement, Possession, Subscription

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
            addons.link(addons.user_works(request.user), apply=True)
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
def add_to_library(request):
    """Record one game you own, typed by hand from the Library page."""
    title = request.POST.get("title", "").strip()[:255]
    store = request.POST.get("store", "").strip()[:40] or "manual"
    try:
        importers.apply(
            request.user,
            [{"store": store, "title": title, "status": "Owned"}],
            "manual",
        )
    except ValueError as e:
        messages.error(request, str(e))
    else:
        messages.success(request, f"Added {title}.")
    return redirect("ml_library")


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


@login_required
@require_POST
def lend(request, possession_id):
    """Note who borrowed a copy; an empty name means it came back."""
    copy = get_object_or_404(Possession, pk=possession_id, user=request.user)
    copy.lent_to = request.POST.get("lent_to", "").strip()[:80]
    copy.save(update_fields=["lent_to"])
    return redirect("ml_work", work_id=copy.work_id)


@login_required
@require_http_methods(["GET", "POST"])
def servers(request):
    """Show the media server mirrors; an administrator can sync one now."""
    if request.method == "POST":
        system = request.POST.get("system", "")
        if not request.user.is_superuser:
            messages.error(request, "Only an administrator can sync servers.")
        elif system not in mirrors.SERVERS or not mirrors.configured(system):
            messages.error(request, "That server is not set up.")
        else:
            tasks.TASKS[system].delay()
            messages.success(request, f"Sync of {mirrors.SERVERS[system][0]} started.")
        return redirect("ml_servers")
    counts = dict(
        Availability.objects.filter(user=request.user)
        .values_list("system")
        .annotate(n=Count("id"))
    )
    rows = [
        {
            "system": system,
            "label": label,
            "needs": " and ".join(needs),
            "configured": mirrors.configured(system),
            "count": counts.get(system, 0),
        }
        for system, (label, needs) in mirrors.SERVERS.items()
    ]
    return render(request, "ledger/servers.html", {"rows": rows})


def _day(text):
    try:
        return date.fromisoformat(text) if text else None
    except ValueError:
        return None


def _price(text):
    """Return a price of at most seven whole digits, or raise ValueError."""
    if not text.strip():
        return None
    try:
        value = Decimal(text.strip())
    except InvalidOperation as e:
        msg = "Price must be a number."
        raise ValueError(msg) from e
    if not value.is_finite() or not 0 <= value < 10**7:
        msg = "Price must be a number."
        raise ValueError(msg)
    return value.quantize(Decimal("0.01"))


def _save_subscription(request):
    post = request.POST
    action = post.get("action", "")
    pk = post.get("id", "")
    mine = Subscription.objects.filter(user=request.user)
    if action == "add":
        name = post.get("name", "").strip()[:60]
        if not name:
            msg = "A name is needed."
            raise ValueError(msg)
        period = post.get("period", "")
        mine.create(
            user=request.user,
            name=name,
            price=_price(post.get("price", "")),
            currency=post.get("currency", "")[:3].upper(),
            period=period if period in Subscription.Period.values else "month",
            renews_on=_day(post.get("renews_on", "")),
            ends_on=_day(post.get("ends_on", "")),
        )
    elif action == "remove" and pk.isdecimal():
        mine.filter(pk=pk).delete()
    elif action == "leaves" and pk.isdecimal():
        Entitlement.objects.filter(
            user=request.user, pk=pk, kind=Entitlement.Kind.SUBSCRIPTION
        ).update(leaves_on=_day(post.get("leaves_on", "")))


@login_required
@require_http_methods(["GET", "POST"])
def subscriptions(request):
    """List what you subscribe to, what it costs and what is leaving."""
    if request.method == "POST":
        try:
            _save_subscription(request)
        except ValueError as e:
            messages.error(request, str(e))
        return redirect("ml_subscriptions")
    return render(
        request,
        "ledger/subscriptions.html",
        {
            "rows": Subscription.objects.filter(user=request.user),
            "totals": spending.monthly_totals(request.user),
            "leaving": spending.leaving(request.user),
            "titles": Entitlement.objects.filter(
                user=request.user, kind=Entitlement.Kind.SUBSCRIPTION
            )
            .select_related("work")
            .order_by("work__title"),
        },
    )


@login_required
def costs(request):
    """Show price paid against hours spent."""
    return render(
        request, "ledger/costs.html", {"rows": spending.cost_rows(request.user)}
    )
