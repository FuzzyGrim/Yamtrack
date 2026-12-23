"""What someone without an account may send: a guest rating and a gift claim."""

from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_not_required, login_required
from django.core import signing
from django.core.cache import cache
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_http_methods, require_safe

from app import public
from app.models import Item, Status
from social import privacy
from social.models import GiftClaim, GuestRating

SALT = "guest-rating"
LINK_DAYS = 7
PER_HOUR = 20
WISHES = 100


def rating_link(request, owner, item_id):
    """Return the address a guest can score this title at, valid for a week."""
    token = signing.dumps([owner.pk, item_id], salt=SALT)
    return request.build_absolute_uri(reverse("guest_rate", args=[token]))


def _allowed(request):
    """Count this address's posts, so a shared link cannot be flooded."""
    key = f"guest:{request.META.get('REMOTE_ADDR', '')}"
    cache.add(key, 0, 3600)
    return cache.incr(key) <= PER_HOUR


@login_not_required
@require_http_methods(["GET", "HEAD", "POST"])
def rate(request, token):
    """Let a guest score the title the link was made for."""
    try:
        owner_id, item_id = signing.loads(token, salt=SALT, max_age=LINK_DAYS * 86400)
    except signing.BadSignature as error:
        raise Http404 from error
    owner = get_object_or_404(get_user_model(), pk=owner_id, is_active=True)
    item = get_object_or_404(Item, pk=item_id)
    sent = False
    if request.method == "POST":
        name = request.POST.get("name", "").strip()[:40]
        score = request.POST.get("score", "")
        if not _allowed(request):
            return HttpResponse("Too many. Try again in an hour.", status=429)
        if name and score.isdecimal() and 1 <= int(score) <= 10:  # noqa: PLR2004
            GuestRating.objects.create(
                owner=owner, item=item, name=name, score=int(score)
            )
            sent = True
    context = {
        "item": item,
        "host": owner,
        "sent": sent,
        # thumbs has three steps, so ten options would repeat the same labels
        "scores": (2, 6, 10) if owner.rating_scale == "thumbs" else range(1, 11),
        "target_user": owner,
    }
    return render(request, "social/guest_rate.html", context)


@login_required
@require_safe
def ratings(request):
    """Show what your guests gave."""
    rows = GuestRating.objects.filter(owner=request.user).select_related("item")[:200]
    return render(request, "social/guest_ratings.html", {"rows": rows})


@login_not_required
@require_http_methods(["GET", "HEAD", "POST"])
def wishlist(request, username):
    """Show what someone plans to get to; visitors can claim one as a gift."""
    owner = public._profile(request, username, "home")
    if not privacy.publishes(owner, "media", request.user):
        raise Http404
    wishes = public._recent(owner, request.user, Status.PLANNING.value, limit=WISHES)
    mine = request.user == owner
    if request.method == "POST" and not mine:
        wanted = {str(media.item_id) for media in wishes}
        item_id = request.POST.get("item", "")
        if item_id not in wanted:
            raise Http404
        if not _allowed(request):
            return HttpResponse("Too many. Try again in an hour.", status=429)
        GiftClaim.objects.get_or_create(owner=owner, item_id=int(item_id))
        return redirect("public_wishlist", username)
    claimed = set()
    if not mine:  # the owner must not learn what is coming
        claimed = set(
            GiftClaim.objects.filter(owner=owner).values_list("item_id", flat=True)
        )
    context = {
        "target_user": owner,
        "rows": [(media.item, media.item_id in claimed) for media in wishes],
        "mine": mine,
    }
    return render(request, "social/wishlist.html", context)
