"""Rename a title and fold a duplicate entry into another, from a card."""

from django.apps import apps
from django.contrib import messages
from django.db import transaction
from django.http import Http404, HttpResponseForbidden
from django.shortcuts import get_object_or_404
from django.views.decorators.http import require_POST

from app import helpers
from app.models import Attachment, Item, MediaTypes
from catalog import merge as works
from catalog.models import Work
from lists.models import CustomListItem

# Shows carry seasons and episodes underneath, so they are not folded here.
UNMERGEABLE = {
    MediaTypes.TV.value,
    MediaTypes.SEASON.value,
    MediaTypes.EPISODE.value,
}
FILL = ("score", "start_date", "end_date")


def _model(media_type):
    return apps.get_model("app", media_type)


def shared(item, user):
    """Return True when somebody else tracks this title too."""
    if item.media_type == MediaTypes.EPISODE.value:
        return True
    return _model(item.media_type).objects.filter(item=item).exclude(user=user).exists()


def candidates(media):
    """Return the user's other titles of the same type, to merge into."""
    item = media.item
    if item.media_type in UNMERGEABLE:
        return []
    mine = _model(item.media_type).objects.filter(user=media.user)
    return (
        Item.objects.filter(pk__in=mine.values("item_id"))
        .exclude(pk=item.pk)
        .order_by("title")
    )


def _tracked(user, item):
    """Answer 404 unless the user tracks the item."""
    if item.media_type == MediaTypes.EPISODE.value or not (
        _model(item.media_type).objects.filter(user=user, item=item).exists()
    ):
        msg = "Not one of your entries."
        raise Http404(msg)
    return item


def _posted_item(request, field, **kwargs):
    """Return the item a form field names; an empty or odd value is a 404."""
    pk = request.POST.get(field, "")
    if not pk.isdecimal():
        msg = "No such title."
        raise Http404(msg)
    return get_object_or_404(Item, pk=pk, **kwargs)


def _own(request):
    """Return the posted item, only if the user tracks it."""
    return _tracked(request.user, _posted_item(request, "item_id"))


@require_POST
def rename(request):
    """Set, or clear, the name of a title."""
    item = _own(request)
    if shared(item, request.user) and not request.user.is_superuser:
        return HttpResponseForbidden("Others track this title too.")
    name = request.POST.get("title", "").strip()
    item.custom_title = name
    if name:
        item.title = name
    item.save(update_fields=["custom_title", "title"])
    if name:
        Work.objects.filter(item=item).update(title=name)
    else:
        messages.info(request, "The original name returns at the next sync.")
    return helpers.redirect_back(request)


@transaction.atomic
def fold(user, source, target):
    """Move the user's entry for source onto target and drop the duplicate."""
    model = _model(source.media_type)
    keep = model.objects.filter(user=user, item=target).order_by("pk").first()
    for row in model.objects.filter(user=user, item=source).order_by("pk"):
        if keep is None:
            row.item = target
            row.save(update_fields=["item"])
            keep = row
            continue
        for name in FILL:
            if hasattr(keep, name) and getattr(keep, name) is None:
                setattr(keep, name, getattr(row, name))
        keep.progress = max(keep.progress, row.progress)
        if row.notes and row.notes not in keep.notes:
            keep.notes = "\n\n".join(filter(None, (keep.notes, row.notes)))
        keep.save()
        row.delete()
    Attachment.objects.filter(user=user, item=source).update(item=target)
    listed = CustomListItem.objects.filter(
        item=source, custom_list__owner=user
    ).select_related("custom_list")
    for entry in listed:
        entry.custom_list.add_item(target)
        entry.delete()
    if not shared(source, user):
        src = Work.objects.filter(item=source).first()
        dst = Work.objects.filter(item=target).first()
        if src and dst:
            works.merge(dst, src)
        elif src:
            src.item = target
            src.save(update_fields=["item"])


@require_POST
def merge_entry(request):
    """Fold this entry into another title the user tracks."""
    source = _own(request)
    target = _posted_item(request, "target", media_type=source.media_type)
    if source.media_type in UNMERGEABLE or source.pk == target.pk:
        return HttpResponseForbidden("These cannot be merged.")
    fold(request.user, source, _tracked(request.user, target))
    messages.success(request, f"Merged into {target.title}.")
    return helpers.redirect_back(request)
