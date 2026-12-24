"""Pages: item page, ownership library, data (export and import)."""

import logging
import zipfile
from urllib.parse import urlencode

import requests
from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_not_required, login_required
from django.db.models import Count, Q
from django.http import HttpResponse, JsonResponse, StreamingHttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.dateparse import parse_date, parse_datetime
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_http_methods, require_POST

from app import activity
from app.models import BasicMedia
from app.providers.services import ProviderAPIError
from app.public import one_per_title, title_key
from catalog import taxonomy
from catalog.models import Work
from gameplay import panel
from ledger import (
    backfill,
    markdown,
    policy,
    services,
    takeout,
    upgrade,
    vault,
    video,
    work_page,
)
from ledger.jsonl_export import export_jsonl
from ledger.jsonl_import import import_jsonl
from ledger.models import BackupRun, Experience, Fit, Opinion, Progress
from ownership import addons, reshelf, spending
from ownership.models import Entitlement, Possession
from relations.models import Relation
from relations.views import soundtrack_plays
from social import privacy
from users.models import ThemeChoices


@login_required
def work_detail(request, work_id):
    """Show the item page: status, ownership, review, relations, details."""
    work = get_object_or_404(Work, pk=work_id)
    user = request.user
    experiences = Experience.objects.filter(
        user=user, work=work, revoked_at__isnull=True
    ).order_by("-ended_at")
    fit = Fit.objects.filter(user=user, work=work).first()
    context = {
        **work_page.context(user, work),
        "fit": fit,
        "fit_hours": round(fit.minutes / 60, 1) if fit and fit.minutes else None,
        "moods": Fit.MOODS,
        "omdb": bool(settings.OMDB_API_KEY) and work.kind in ("movie", "show"),
        "progress": Progress.objects.filter(user=user, work=work),
        "experiences": experiences,
        "entries": Opinion.objects.filter(
            user=user, work=work, experience__isnull=False
        ),
        "possessions": Possession.objects.filter(user=user, work=work),
        "cost_rows": [r for r in spending.cost_rows(user) if r["work"].id == work.id],
        "claims": work.claims.all(),
        "play": panel.panel(user, work),
        "soundtracks": soundtrack_plays(user, work),
        "relation_types": Relation.Type.choices,
        "ids": work.external_ids.all(),
        "share_rows": privacy.form_rows(user, work),
        "editions": work.editions.all(),
        "history": _history(user, work),
        "book_categories": taxonomy.names(),
    }
    return render(request, "ledger/work_detail.html", context)


logger = logging.getLogger(__name__)


def _history(user, work):
    """Return the tracker timeline of a work, newest first."""
    if not work.item_id:
        return []
    medias = BasicMedia.objects.filter_media_prefetch(
        user,
        work.item.media_id,
        work.item.media_type,
        work.item.source,
        season_number=work.item.season_number,
    )
    rows = activity.work_history(user, medias, work.item.media_type)
    return sorted(rows, key=lambda r: r["date"], reverse=True)[:20]


@login_required
def components(request):
    """Show every shared component in any theme, without saving the theme."""
    theme = request.GET.get("theme", "")
    if theme in ThemeChoices.values:
        request.user.theme = theme  # this response only
    return render(
        request,
        "ledger/components.html",
        {"themes": ThemeChoices.choices, "sample": 4},
    )


@login_required
@require_POST
def edition(request, work_id):
    """Add an edition to a work, or take one of mine away."""
    work = get_object_or_404(Work, pk=work_id)
    remove = request.POST.get("remove", "")
    if remove.isdigit():
        # only hand made ones: seasons and tracked editions carry an item
        work.editions.filter(
            pk=remove, item=None, experiences=None, opinions=None
        ).delete()
    elif title := request.POST.get("title", "").strip()[:200]:
        try:
            released = parse_date(request.POST.get("released", ""))
        except ValueError:
            released = None
        work.editions.get_or_create(title=title, defaults={"release_date": released})
    return redirect(reverse("ml_work", args=[work.id]) + "#editions")


@login_required
@require_POST
def log(request, work_id):
    """Log a viewing, play or read."""
    work = get_object_or_404(Work, pk=work_id)
    when = (
        parse_datetime(request.POST.get("when", ""))
        if request.POST.get("when")
        else None
    )
    services.log_experience(
        request.user,
        work,
        when=when,
        rating=services.parse_rating(
            request.POST.get("rating", ""), request.user.rating_scale
        ),
        review=request.POST.get("review", ""),
        spoiler=request.POST.get("spoiler") == "on",
    )
    messages.success(request, "Logged.")
    return redirect("ml_work", work_id=work.id)


@login_required
@require_POST
def add_video(request):
    """Add a YouTube video by link and plan it."""
    url = request.POST.get("url", "")
    add = video.add_feed if video.feed_ref(url) else video.add_video
    try:
        work = add(request.user, url)
    except video.VideoError as e:
        messages.error(request, str(e))
        return redirect("ml_videos")
    except (requests.RequestException, ProviderAPIError):
        messages.error(request, "Could not reach the video site to read the title")
        return redirect("ml_videos")
    return redirect("ml_work", work.id)


@login_required
@require_POST
def import_watch_history(request):
    """Log the YouTube watches in a Google Takeout watch-history.json."""
    upload = request.FILES.get("file")
    if upload is None:
        messages.error(request, "Choose a watch-history.json file")
        return redirect("ml_videos")
    try:
        added = takeout.import_history(request.user, upload.read())
    except video.VideoError as e:
        messages.error(request, str(e))
    else:
        messages.success(request, f"Added {added} watches.")
    return redirect("ml_videos")


@login_required
@require_POST
def rate(request, work_id):
    """Set the overall rating and review by hand."""
    work = get_object_or_404(Work, pk=work_id)
    services.set_standing(
        request.user,
        work,
        services.parse_rating(
            request.POST.get("rating", ""),
            request.user.rating_scale,
            Opinion.objects.filter(user=request.user, work=work, experience=None)
            .values_list("rating", flat=True)
            .first(),
        ),
        request.POST.get("review", ""),
        spoiler=request.POST.get("spoiler") == "on",
    )
    if "tags" in request.POST:
        typed = (t.strip()[:40] for t in request.POST["tags"].split(","))
        Opinion.objects.filter(user=request.user, work=work, experience=None).update(
            tags=list(dict.fromkeys(t for t in typed if t))
        )
    return redirect("ml_work", work_id=work.id)


class _Played:
    """A tracked game with no store entry, shown so nothing you play is missing."""

    pk = None
    hidden = False
    store = "played"

    def __init__(self, work):
        """Wrap the work of a tracked game."""
        self.work = work


def _played_without_store(user, query):
    """Works of tracked games that have no entitlement, as library tiles."""
    owned = Entitlement.objects.filter(user=user).values("work")
    works = (
        Work.objects.filter(item__game__user=user)
        .exclude(pk__in=owned)
        .select_related("item")
        .distinct()
    )
    if query:
        works = works.filter(title__icontains=query)
    # "Bloodborne: Complete Edition" is the same game as an owned "Bloodborne"
    owned_titles = {
        t.lower()
        for t in Entitlement.objects.filter(user=user).values_list(
            "work__title", flat=True
        )
    }

    def has_entry(title):
        t = title.lower()
        return any(t.startswith((o + ":", o + " -")) for o in owned_titles)

    return [_Played(w) for w in works.order_by("title") if not has_entry(w.title)]


@login_required
def library(request):
    """List entitlements, filtered by store, never played or subscription only."""
    rows = Entitlement.objects.filter(user=request.user).select_related(
        "work", "work__item"
    )
    store = request.GET.get("store", "")
    mode = request.GET.get("filter", "")
    query = request.GET.get("q", "").strip()
    counts = dict(
        Entitlement.objects.filter(user=request.user)
        .values_list("store")
        .annotate(n=Count("id"))
        .order_by("store")
    )
    if store:
        rows = rows.filter(store=store)
    if query:
        rows = rows.filter(work__title__icontains=query)
    kind = request.GET.get("kind", "")
    addon_q = Q(work__relations_out__type="addon") & ~Q(
        work__relations_out__status="rejected"
    )
    n_addons = (
        Entitlement.objects.filter(user=request.user)
        .filter(addon_q)
        .values("work")
        .distinct()
        .count()
    )
    if mode == "addons":
        rows = rows.filter(addon_q)
    else:
        rows = rows.exclude(
            work__in=addons.addon_works(
                accepted_only=not request.user.hide_guessed_addons
            )
        )
    if kind:
        rows = rows.filter(work__kind=kind)
    if mode == "subscription":
        rows = rows.filter(kind="subscription")
    played = Experience.objects.filter(user=request.user).values("work")
    if mode == "unplayed":
        rows = rows.exclude(work__in=played).exclude(
            kind__in=["subscription", "family_share"]
        )
    stores = (
        Entitlement.objects.filter(user=request.user)
        .values_list("store", flat=True)
        .distinct()
    )
    tiles = one_per_title(rows)
    played = _played_without_store(request.user, query)
    chips = sorted(counts.items())
    if played and not mode and kind in {"", "game"}:
        if not store or store == "played":
            tiles = sorted([*tiles, *played], key=lambda t: t.work.title.lower())
        chips.append(("played", len(played)))
        counts["played"] = len(played)
    return render(
        request,
        "ledger/library.html",
        {
            "rows": tiles,
            "stores": sorted(stores),
            "chips": chips,
            "total": sum(counts.values()),
            "n_addons": n_addons,
            "kind": kind,
            "kinds": sorted(
                Work.objects.filter(entitlements__user=request.user)
                .values_list("kind", flat=True)
                .distinct()
            ),
            "q": query,
            "store": store,
            "mode": mode,
        },
    )


@login_required
@require_POST
def library_hide(request, pk):
    """Flip one library entry between public and hidden; return its tile."""
    e = get_object_or_404(Entitlement, pk=pk, user=request.user)
    e.hidden = not e.hidden
    # the tile stands for every copy of the title, so all of them follow it
    mine = Entitlement.objects.filter(user=request.user)
    key = title_key(e.work)
    copies = [c for c in mine.select_related("work") if title_key(c.work) == key]
    mine.filter(pk__in=[c.pk for c in copies]).update(hidden=e.hidden)
    e.store_list = sorted({c.store for c in copies})
    e.stores = ", ".join(e.store_list)
    return render(request, "ledger/_lib_tile.html", {"e": e})


@login_required
@require_POST
def library_hide_store(request):
    """Hide or show every entry of one store on the public pages."""
    store = request.POST.get("store", "")
    hide = request.POST.get("action") == "hide"
    Entitlement.objects.filter(user=request.user, store=store).update(hidden=hide)
    response = redirect("ml_library")
    response["Location"] += "?" + urlencode({"store": store})
    return response


def _next(request):
    """Where to go back to: a local settings page, never an outside address."""
    target = request.POST.get("next", "")
    return (
        target if url_has_allowed_host_and_scheme(target, None) else "/settings/import"
    )


def _vault_import(request, upload):
    """Apply an edited vault zip and report what happened."""
    try:
        result = vault.import_vault(request.user, upload.read())
    except ValueError as e:
        messages.error(request, str(e))
        return
    messages.success(
        request,
        f"Vault: {result['applied']} applied, {result.get('notes', 0)} notes, "
        f"{result['unchanged']} unchanged, "
        f"{len(result['conflicts'])} changed since export (skipped): "
        f"{', '.join(result['conflicts'][:5])}",
    )


@login_required
@require_http_methods(["GET", "POST"])
def data(request):
    """Export, import and ledger sync."""
    if request.method == "POST":
        action = request.POST.get("action")
        upload = request.FILES.get("file")
        try:
            _data_action(request, action, upload)
        except (ValueError, KeyError, TypeError, zipfile.BadZipFile):
            logger.info("Unreadable upload for %s", action, exc_info=True)
            messages.error(
                request, "That file could not be read. Check it is the right export."
            )
        return redirect(_next(request))
    return redirect("import_data")


def _data_action(request, action, upload):
    """Run one button of the data page."""
    if action == "sync":
        messages.success(request, f"Synced: {backfill.run()}")
    elif action == "import_jsonl" and upload:
        lines = upload.read().decode().splitlines()
        messages.success(request, f"Imported: {import_jsonl(request.user, lines)}")
    elif action == "reshelf":
        try:
            moved = reshelf.reshelf(request.user, request.POST.get("target", ""))
        except ValueError as e:
            messages.error(request, str(e))
        else:
            messages.success(request, f"Moved {moved} games out of Planning.")
    elif action == "import_vault" and upload:
        _vault_import(request, upload)
    elif action == "import_markdown" and upload:
        applied = markdown.import_markdown(request.user, upload.read())
        messages.success(request, f"Applied {applied} files.")


@login_required
def export_jsonl_view(request):
    """Download the JSONL export."""
    response = StreamingHttpResponse(
        (line + "\n" for line in export_jsonl(request.user)),
        content_type="application/x-ndjson",
    )
    response["Content-Disposition"] = 'attachment; filename="medialedger.jsonl"'
    return response


@login_required
def export_vault_view(request):
    """Download the whole vault as a zip."""
    response = HttpResponse(
        vault.export_vault(request.user), content_type="application/zip"
    )
    response["Content-Disposition"] = 'attachment; filename="medialedger-vault.zip"'
    return response


@login_required
def export_markdown_view(request):
    """Download the Markdown export as a zip."""
    response = HttpResponse(
        markdown.export_markdown(request.user), content_type="application/zip"
    )
    response["Content-Disposition"] = 'attachment; filename="medialedger-markdown.zip"'
    return response


@login_required
@require_POST
def backups(request):
    """Run the configured backup jobs, or restore-test the newest backup."""
    if not request.user.is_superuser:
        messages.error(request, "Only an administrator can run backups.")
    elif request.POST.get("action") == "test":
        run = BackupRun.objects.filter(ok=True).exclude(path="").first()
        if run is None:
            messages.error(request, "No backup to test yet.")
        else:
            ok, detail = policy.restore_test(run.path)
            messages.success(
                request, f"Restore test {'passed' if ok else 'FAILED'}: {detail}"
            )
    else:
        runs = [policy.run_job(job) for job in policy.load_jobs()]
        messages.success(
            request,
            f"Ran {len(runs)} backup job(s): "
            + ", ".join(f"{r.job} {'ok' if r.ok else 'failed'}" for r in runs),
        )
    return redirect(_next(request))


@login_not_required
def status(_request):
    """Public health summary for monitors: no names, no counts of your data."""
    return JsonResponse(upgrade.status())
