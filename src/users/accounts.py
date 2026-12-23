"""Appearance, profile photo and linked sub-accounts."""

import io
from urllib.parse import urlsplit

from django.contrib import messages
from django.contrib.auth import get_user_model, login
from django.contrib.auth.decorators import login_not_required
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect
from django.views.decorators.http import require_GET, require_POST
from PIL import Image, ImageOps, UnidentifiedImageError

from users.models import RatingScaleChoices, ThemeChoices

BACKEND = "django.contrib.auth.backends.ModelBackend"
MAX_UPLOAD = 5 * 1024 * 1024
MAX_LINK = 500
AVATAR_PX = 256
MAIN_KEY = "main_account_id"


def _same_or_related(user, other):
    """Return True for yourself, your sub-accounts and your owners."""
    return (
        user.pk == other.pk or user.is_ancestor_of(other) or other.is_ancestor_of(user)
    )


@require_POST
def set_theme(request):
    """Save the colour theme."""
    theme = request.POST.get("theme", "")
    if theme in ThemeChoices.values:
        request.user.theme = theme
        request.user.save(update_fields=["theme"])
    else:
        messages.error(request, "Unknown theme.")
    return redirect("account")


@require_POST
def set_rating_scale(request):
    """Save how ratings are shown; stored values never change."""
    scale = request.POST.get("rating_scale", "")
    if scale in RatingScaleChoices.values:
        request.user.rating_scale = scale
        request.user.save(update_fields=["rating_scale"])
    else:
        messages.error(request, "Unknown rating scale.")
    return redirect("account")


def avatar_bytes(upload):
    """Return the upload cropped square as a small JPEG, or raise ValueError."""
    try:
        image = Image.open(upload)
        image.load()
        # a phone photo is stored sideways with a tag saying which way is up
        image = ImageOps.exif_transpose(image).convert("RGB")
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as e:
        msg = "That file is not an image I can read."
        raise ValueError(msg) from e
    side = min(image.size)
    left, top = (image.width - side) // 2, (image.height - side) // 2
    image = image.crop((left, top, left + side, top + side)).resize(
        (AVATAR_PX, AVATAR_PX)
    )
    out = io.BytesIO()
    image.save(out, "JPEG", quality=85)
    return out.getvalue()


def is_picture_link(link):
    """Return True for a web address or a path on this server."""
    if len(link) > MAX_LINK or "\\" in link or any(c.isspace() for c in link):
        return False
    if link.startswith("/"):
        return not link.startswith("//")
    parts = urlsplit(link)
    return parts.scheme in {"http", "https"} and bool(parts.netloc)


@require_POST
def upload_avatar(request):
    """Keep a linked photo's address, or store an upload as a small square JPEG."""
    upload = request.FILES.get("avatar")
    link = request.POST.get("avatar_url", "").strip()
    if request.POST.get("remove"):
        request.user.avatar, request.user.avatar_url = None, ""
    elif upload is None and link:
        if not is_picture_link(link):
            messages.error(request, "Use a link starting with https://, http:// or /.")
            return redirect("account")
        # no copy: the picture stays where it already is
        request.user.avatar, request.user.avatar_url = None, link
    elif upload is None or upload.size > MAX_UPLOAD:
        messages.error(request, "Choose an image under 5 MB.")
        return redirect("account")
    else:
        try:
            request.user.avatar = avatar_bytes(upload)
            request.user.avatar_url = ""
        except ValueError as e:
            messages.error(request, str(e))
            return redirect("account")
    request.user.save(update_fields=["avatar", "avatar_url"])
    messages.success(request, "Profile photo updated.")
    return redirect("account")


@login_not_required
@require_GET
def avatar(request, username):
    """Serve a profile photo: a public profile's to anyone, else only to family."""
    target = get_object_or_404(get_user_model(), username=username)
    viewer = request.user
    family = viewer.is_authenticated and _same_or_related(viewer, target)
    if not target.avatar or (target.profile_private and not family):
        raise Http404
    response = HttpResponse(bytes(target.avatar), content_type="image/jpeg")
    response["Cache-Control"] = "private, max-age=300"
    response["X-Content-Type-Options"] = "nosniff"
    return response


@require_POST
def add_sub_account(request):
    """Create an account below yours. It has its own library, and you can switch in."""
    model = get_user_model()
    name = request.POST.get("username", "").strip()
    # no password: a household profile, reachable only by switching into it
    password = request.POST.get("password", "")
    if request.user.is_demo:
        messages.error(request, "Not available for the demo account.")
    elif not name or model.objects.filter(username__iexact=name).exists():
        messages.error(request, "Pick a username that is not taken.")
    else:
        try:
            if password:
                validate_password(password)
        except ValidationError as e:
            messages.error(request, " ".join(e.messages))
        else:
            model.objects.create_user(
                username=name, password=password or None, parent=request.user
            )
            messages.success(request, f"Account {name} added.")
    return redirect("account")


@require_POST
def switch_account(request, username):
    """Become one of your sub-accounts."""
    target = get_object_or_404(get_user_model(), username=username)
    if not request.user.is_ancestor_of(target):
        raise Http404
    main_id = request.session.get(MAIN_KEY) or request.user.pk
    login(request, target, backend=BACKEND)
    request.session[MAIN_KEY] = main_id
    return redirect("home")


@require_POST
def switch_back(request):
    """Return to the account you switched from."""
    main = get_user_model().objects.filter(pk=request.session.get(MAIN_KEY)).first()
    if main is None or not main.is_ancestor_of(request.user):
        raise Http404
    login(request, main, backend=BACKEND)
    return redirect("account")
