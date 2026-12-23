"""Quotes and screenshots kept on a title."""

from django.contrib import messages
from django.contrib.auth.decorators import login_not_required
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404
from django.views.decorators.http import require_POST, require_safe
from PIL import Image, UnidentifiedImageError

from app import helpers, title_extras
from app.models import Attachment, Item
from social import privacy

MAX_IMAGE = 5 * 1024 * 1024
MAX_TEXT = 2000
TYPES = {
    "PNG": "image/png",
    "JPEG": "image/jpeg",
    "WEBP": "image/webp",
    "GIF": "image/gif",
}
AUDIO = (
    (b"\x1a\x45\xdf\xa3", "audio/webm"),
    (b"OggS", "audio/ogg"),
    (b"ID3", "audio/mpeg"),
    (b"\xff\xfb", "audio/mpeg"),
    (b"\xff\xf3", "audio/mpeg"),
)


def _audio_type(head):
    """Name a voice note by its first bytes, or None."""
    for magic, kind in AUDIO:
        if head.startswith(magic):
            return kind
    return "audio/mp4" if head[4:8] == b"ftyp" else None


def _image(upload):
    """Return (bytes, content type) of an image or voice note within the limit."""
    if upload.size > MAX_IMAGE:
        msg = "The file is larger than 5 MB."
        raise ValueError(msg)
    kind = _audio_type(upload.read(12))
    upload.seek(0)
    if kind:
        return upload.read(), kind
    try:
        with Image.open(upload) as picture:
            kind = TYPES[picture.format]
            picture.verify()
    except (
        KeyError,
        OSError,
        SyntaxError,
        ValueError,
        UnidentifiedImageError,
        Image.DecompressionBombError,
    ) as error:
        msg = "Only PNG, JPEG, WebP, GIF or a sound recording."
        raise ValueError(msg) from error
    upload.seek(0)
    return upload.read(), kind


@require_POST
def add(request, item_id):
    """Keep a quote, a screenshot or both on a title."""
    item = get_object_or_404(Item, pk=item_id)
    text = request.POST.get("text", "").strip()[:MAX_TEXT]
    upload = request.FILES.get("image")
    try:
        image, kind = _image(upload) if upload else (None, "")
    except ValueError as error:
        messages.error(request, str(error))
    else:
        if image or text:
            Attachment.objects.create(
                user=request.user,
                item=item,
                text=text,
                image=image,
                content_type=kind,
            )
        else:
            messages.error(request, "Write a quote or pick an image.")
    return helpers.redirect_back(request)


@login_not_required
@require_safe
def show(request, pk):
    """Serve a screenshot to whoever may read the owner's notes on that title."""
    row = get_object_or_404(
        Attachment.objects.select_related("user", "item"), pk=pk, image__isnull=False
    )
    own = request.user.is_authenticated and request.user.pk == row.user_id
    if not own and not (
        privacy.publishes(row.user, "notes", request.user)
        and title_extras.entry_visible(row.user, request.user, row.item, "review")
    ):
        raise Http404
    return HttpResponse(bytes(row.image), content_type=row.content_type)


@require_POST
def delete(request, pk):
    """Remove one of your own attachments."""
    get_object_or_404(Attachment, pk=pk, user=request.user).delete()
    return helpers.redirect_back(request)
