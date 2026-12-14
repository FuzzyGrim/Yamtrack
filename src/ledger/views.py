"""Pages: item page, ownership library, data (export and import)."""

import requests
from django.contrib import messages
from django.contrib.auth.decorators import login_not_required, login_required
from django.db.models import Count, Q
from django.http import HttpResponse, JsonResponse, StreamingHttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.dateparse import parse_datetime
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_http_methods, require_POST

from catalog.models import Work
from gameplay import panel
from ledger import backfill, markdown, policy, services, upgrade, vault, video
from ledger.jsonl_export import export_jsonl
from ledger.jsonl_import import import_jsonl
from ledger.models import BackupRun, Experience, Opinion, Progress
from ownership import reshelf, state
from ownership import standing as standing_mod
from ownership.models import Entitlement, Possession
from relations.models import FranchiseMembership, Relation
from relations.views import soundtrack_plays


@login_required
def work_detail(request, work_id):
    """Show the item page: status, ownership, review, relations, details."""
    work = get_object_or_404(Work, pk=work_id)
    user = request.user
    experiences = Experience.objects.filter(
        user=user, work=work, revoked_at__isnull=True
    ).order_by("-ended_at")
    franchise_ids = FranchiseMembership.objects.filter(work=work).values("franchise")
    context = {
        "work": work,
        "progress": Progress.objects.filter(user=user, work=work),
        "experiences": experiences,
        "standing": Opinion.objects.filter(
            user=user, work=work, experience=None
        ).first(),
        "entries": Opinion.objects.filter(
            user=user, work=work, experience__isnull=False
        ),
        "where": standing_mod.standing(user, work),
        "ownership": state.state(user, work),
        "possessions": Possession.objects.filter(user=user, work=work),
        "relations": Relation.objects.filter(from_work=work)
        .exclude(status="rejected")
        .select_related("to_work"),
        "franchise_works": FranchiseMembership.objects.filter(
            franchise__in=franchise_ids
        )
        .exclude(work=work)
        .select_related("work", "franchise"),
        "claims": work.claims.all(),
        "play": panel.panel(user, work),
        "soundtracks": soundtrack_plays(user, work),
        "relation_types": Relation.Type.choices,
        "ids": work.external_ids.all(),
    }
    return render(request, "ledger/work_detail.html", context)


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
        rating=services.parse_rating(request.POST.get("rating", "")),
        review=request.POST.get("review", ""),
        spoiler=request.POST.get("spoiler") == "on",
    )
    messages.success(request, "Logged.")
    return redirect("ml_work", work_id=work.id)


@login_required
@require_POST
def add_video(request):
    """Add a YouTube video by link and plan it."""
    try:
        work = video.add_video(request.user, request.POST.get("url", ""))
    except video.VideoError as e:
        messages.error(request, str(e))
        return redirect("ml_videos")
    except requests.RequestException:
        messages.error(request, "Could not reach YouTube to read the title")
        return redirect("ml_videos")
    return redirect("ml_work", work.id)


@login_required
@require_POST
def rate(request, work_id):
    """Set the overall rating and review by hand."""
    work = get_object_or_404(Work, pk=work_id)
    services.set_standing(
        request.user,
        work,
        services.parse_rating(request.POST.get("rating", "")),
        request.POST.get("review", ""),
        spoiler=request.POST.get("spoiler") == "on",
    )
    return redirect("ml_work", work_id=work.id)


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
        rows = rows.exclude(work__in=Work.objects.filter(relations_out__type="addon"))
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
    return render(
        request,
        "ledger/library.html",
        {
            "rows": rows.order_by("work__title"),
            "stores": sorted(stores),
            "chips": sorted(counts.items()),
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
        f"Vault: {result['applied']} applied, {result['unchanged']} unchanged, "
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
        return redirect(_next(request))
    return redirect("import_data")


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
