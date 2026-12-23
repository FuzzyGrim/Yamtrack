"""Who is reading a music page: its owner, or a visitor who only looks."""

from django.db.models import Q
from django.http import Http404
from django.shortcuts import get_object_or_404

from social import privacy
from users.models import User


def context(request, username):
    """Return the owner and how to draw the page, or 404 when it is not offered."""
    viewer = request.user
    if viewer.is_authenticated and viewer.username.lower() == username.lower():
        return {"owner": viewer, "readonly": False, "base": "base.html"}
    owner = get_object_or_404(User, username__iexact=username)
    if owner.profile_private or not privacy.publishes(owner, "music", viewer):
        raise Http404
    return {
        "owner": owner,
        "target_user": owner,
        "readonly": True,
        "base": "app/visitor_base.html",
        "show_words": privacy.publishes(owner, "notes", viewer),
        "show_ratings": privacy.publishes(owner, "ratings", viewer),
        "show_dates": privacy.publishes(owner, "dates", viewer),
    }


def listens(request, page, qs):
    """Narrow listens to what this reader may see."""
    if page["readonly"]:
        return privacy.public_listens(page["owner"], request.user, qs)
    return qs


def words(page, qs):
    """Narrow takes or notes: a visitor reads only those marked public."""
    if not page["readonly"]:
        return qs
    if not page["show_words"]:
        return qs.none()
    return qs.filter(visibility="public")


def hidden(request, page):
    """Return work ids the owner keeps from this reader."""
    if not page["readonly"]:
        return set()
    return privacy.hidden_works(page["owner"], request.user)


def not_hidden(request, page, release):
    """404 a page that belongs to an album kept from this reader."""
    if release is not None and release.work_id in hidden(request, page):
        raise Http404


def only_public(prefix):
    """Return the filter a visitor's prefetch of takes needs."""
    return Q(**{f"{prefix}visibility": "public"})
