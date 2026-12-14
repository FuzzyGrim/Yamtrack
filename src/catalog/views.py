"""Duplicate works: list them and merge."""

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from catalog import merge
from catalog.models import BookDetail, ComicDetail, Kind, Work


@login_required
def duplicates(request):
    """List groups of works that look like the same thing."""
    return render(
        request, "ledger/duplicates.html", {"groups": merge.find_duplicates()}
    )


@login_required
@require_POST
def merge_works(request):
    """Merge the chosen works into the first one."""
    ids = [int(i) for i in request.POST.getlist("work") if i.isdigit()]
    works = {w.id: w for w in Work.objects.filter(id__in=ids)}
    ordered = [works[i] for i in ids if i in works]
    if len(ordered) < 2:  # noqa: PLR2004
        messages.error(request, "Pick at least two works.")
        return redirect("ml_duplicates")
    target = get_object_or_404(Work, pk=request.POST.get("target", ordered[0].id))
    for work in ordered:
        if work.pk != target.pk:
            merge.merge(target, work)
    messages.success(request, f"Merged into {target.title}.")
    return redirect("ml_duplicates")


COMIC_FIELDS = (
    "origin",
    "format",
    "demographic",
    "publication_status",
    "reading_direction",
)


@login_required
@require_POST
def edit_facets(request, work_id):
    """Save the typed book or comic facts of a work."""
    work = get_object_or_404(Work, pk=work_id)
    post = request.POST
    if work.kind == Kind.COMIC:
        detail, _ = ComicDetail.objects.get_or_create(work=work)
        for name in COMIC_FIELDS:
            choices = dict(ComicDetail._meta.get_field(name).choices)
            if post.get(name, "") in choices:
                setattr(detail, name, post.get(name, ""))
        detail.colour = {"yes": True, "no": False}.get(post.get("colour", ""))
        detail.authors = post.get("authors", "")[:500]
        detail.save()
    elif work.kind == Kind.BOOK:
        detail, _ = BookDetail.objects.get_or_create(work=work)
        detail.authors = post.get("authors", "")[:500]
        detail.isbn = post.get("isbn", "")[:20]
        detail.publisher = post.get("publisher", "")[:200]
        detail.narrator = post.get("narrator", "")[:200]
        detail.pages = int(post["pages"]) if post.get("pages", "").isdigit() else None
        detail.audiobook = bool(post.get("audiobook"))
        detail.save()
    return redirect("ml_work", work_id=work.id)


@login_required
def browse(request):
    """Browse comics or books by their facets."""
    kind = request.GET.get("kind", Kind.COMIC)
    if kind == Kind.BOOK:
        works = Work.objects.filter(kind=Kind.BOOK).select_related("book", "item")
        if request.GET.get("audiobook"):
            works = works.filter(book__audiobook=True)
        filters = []
    else:
        kind = Kind.COMIC
        works = Work.objects.filter(kind=Kind.COMIC).select_related("comic", "item")
        filters = []
        for name in COMIC_FIELDS:
            field = ComicDetail._meta.get_field(name)
            value = request.GET.get(name, "")
            if value:
                works = works.filter(**{f"comic__{name}": value})
            filters.append((name, field.verbose_name.title(), field.choices, value))
    return render(
        request,
        "catalog/browse.html",
        {"kind": kind, "works": works[:300], "filters": filters},
    )
