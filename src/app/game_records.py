"""Editable data blocks on a game: playthroughs, reviews, system and account data."""

import json
from datetime import UTC, datetime

from django.contrib.auth.decorators import login_required
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, render
from django.utils.dateparse import parse_date
from django.utils.translation import gettext as _
from django.views.decorators.http import require_http_methods, require_POST

from app.models import Game, GameRecord, Item, MediaTypes

KINDS = GameRecord.Kind
SYSTEM_DEFAULT = ["CPU", "GPU", "RAM", "OS", "Kernel", "Launcher", "Settings"]
ACCOUNT_DEFAULT = ["Platform", "Account name", "Level", "Hours", "Notes"]
MAX_UPLOAD = 5_000_000


def account_facts(user, item_ids):
    """Return {item_id: [[name, value], ...]} from each game's account records."""
    found = {}
    rows = GameRecord.objects.filter(
        user=user, item_id__in=item_ids, kind=KINDS.ACCOUNT
    ).order_by("-updated_at")
    for rec in rows:
        shown = [[n, v] for n, v in rec.fields if str(v).strip()]
        found.setdefault(rec.item_id, []).extend(shown)
    return {k: v[:4] for k, v in found.items()}


def _item(item_id):
    return get_object_or_404(Item, pk=item_id, media_type=MediaTypes.GAME.value)


def _panel(request, item, kind=""):
    records = GameRecord.objects.filter(user=request.user, item=item)
    kinds = [
        {"value": k, "label": label, "count": records.filter(kind=k).count()}
        for k, label in KINDS.choices
    ]
    shown = records.filter(kind=kind) if kind else records
    return render(
        request,
        "app/components/game_records.html",
        {"item": item, "records": shown, "kinds": kinds, "active": kind},
    )


@login_required
@require_POST
def hide(request, item_id):
    """Flip one game between public and hidden; return the toggle button."""
    item = _item(item_id)
    game = get_object_or_404(Game, user=request.user, item=item)
    game.hidden = not game.hidden
    game.save(update_fields=["hidden"])
    response = render(
        request,
        "app/components/game_hide.html",
        {"item": item, "hidden": game.hidden},
    )
    text = _("Hidden from public pages.") if game.hidden else _("Shown publicly.")
    response["HX-Trigger"] = json.dumps({"ml:saved": str(text)})
    return response


@login_required
def panel(request, item_id):
    """Render the data panel of a game, optionally filtered by kind."""
    return _panel(request, _item(item_id), request.GET.get("kind", ""))


@login_required
@require_POST
def add(request, item_id, kind):
    """Create a record of one kind with sensible empty fields, then show the panel."""
    item = _item(item_id)
    if kind not in KINDS.values:
        return HttpResponse(status=400)
    names = {"system": SYSTEM_DEFAULT, "account": ACCOUNT_DEFAULT}.get(kind, [])
    GameRecord.objects.create(
        user=request.user,
        item=item,
        kind=kind,
        title=KINDS(kind).label,
        fields=[[n, ""] for n in names],
        happened_on=datetime.now(tz=UTC).date(),
        source="manual",
    )
    return _panel(request, item, kind)


@login_required
@require_http_methods(["GET", "POST", "DELETE"])
def record(request, pk):
    """Show, save (POST) or delete one record."""
    rec = get_object_or_404(GameRecord, pk=pk, user=request.user)
    if request.method == "DELETE":
        rec.delete()
        return HttpResponse()
    if request.method == "POST":
        rec.title = request.POST.get("title", "")[:200]
        rec.text = request.POST.get("text", "")
        rec.happened_on = parse_date(request.POST.get("happened_on", "")) or None
        pairs = zip(
            request.POST.getlist("fname"), request.POST.getlist("fvalue"), strict=False
        )
        rec.fields = [[n.strip(), v] for n, v in pairs if n.strip()]
        rec.save()
    template = (
        "app/components/game_record_form.html"
        if request.GET.get("edit")
        else "app/components/game_record.html"
    )
    return render(request, template, {"rec": rec})


@login_required
@require_POST
def import_file(request, item_id):
    """Import a Markdown report as a playthrough or a Warframe JSON as account data."""
    item = _item(item_id)
    upload = request.FILES.get("file")
    if upload and upload.size < MAX_UPLOAD:
        body = upload.read().decode("utf-8", errors="replace")
        if upload.name.lower().endswith(".json"):
            _from_json(request.user, item, body)
        else:
            GameRecord.objects.create(
                user=request.user,
                item=item,
                kind=GameRecord.Kind.PLAYTHROUGH,
                title=upload.name.rsplit(".", 1)[0][:200],
                text=body,
                source="import:markdown",
            )
    return _panel(request, item)


def _clean(name):
    """Drop the private-use platform glyphs Warframe appends to names."""
    return "".join(c for c in str(name) if c.isprintable())


def _from_json(user, item, body):
    """Turn a Warframe profile export (Results[0].Stats) into an account record."""
    try:
        result = json.loads(body)["Results"][0]
    except (ValueError, KeyError, IndexError, TypeError):
        return
    stats = result.get("Stats", {})
    created = (result.get("Created") or {}).get("$date", {}).get("$numberLong")
    rows = [
        ["Account name", _clean(result.get("DisplayName", ""))],
        ["Account level", result.get("PlayerLevel", "")],
        ["Mastery rank", stats.get("Rank", "")],
        [
            "Time in missions (Warframe export)",
            f"{stats.get('TimePlayedSec', 0) / 3600:.0f} h",
        ],
        ["Missions completed", stats.get("MissionsCompleted", "")],
        ["Missions failed", stats.get("MissionsFailed", "")],
        ["Missions quit", stats.get("MissionsQuit", "")],
        ["Deaths", stats.get("Deaths", "")],
        ["Melee kills", stats.get("MeleeKills", "")],
        ["Fish caught", stats.get("FishCount", "")],
        ["Ciphers solved", stats.get("CiphersSolved", "")],
        ["Pickups", stats.get("PickupCount", "")],
        ["Credits earned", stats.get("Income", "")],
        ["Weapons used", len(stats.get("Weapons", []))],
        ["Enemies met", len(stats.get("Enemies", []))],
    ]
    rows += [
        [f"Standing: {a.get('Tag')}", a.get("Standing", "")]
        for a in result.get("Affiliations", [])
    ]
    when = (
        datetime.fromtimestamp(int(created) / 1000, tz=UTC).date() if created else None
    )
    GameRecord.objects.create(
        user=user,
        item=item,
        kind=GameRecord.Kind.ACCOUNT,
        title="Account export",
        fields=[[k, str(v)] for k, v in rows if v != ""],
        happened_on=when,
        source="import:json",
    )
