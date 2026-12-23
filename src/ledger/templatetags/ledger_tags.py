"""Template helpers for the ledger sections inside Settings."""

from django import template

from app import formatters
from ledger import navigation, richtext
from ledger.models import BackupRun
from ownership import reshelf

register = template.Library()
HALF = 0.5


@register.simple_tag
def reshelf_count(user):
    """How many owned, never-started games sit in Planning."""
    return reshelf.candidates(user).count()


@register.simple_tag
def backup_runs():
    """Return the most recent backup runs, newest first."""
    return list(BackupRun.objects.all()[:5])


@register.simple_tag
def sidebar_groups(user, path, params):
    """Return the grouped sidebar for this user and page."""
    return navigation.build(user, path, user.get_enabled_media_types(), params)


@register.simple_tag
def public_groups(owner, path, params):
    """Return the owner's sidebar as a visitor sees it."""
    return navigation.build_public(owner, path, params)


@register.inclusion_tag("social/_thread.html", takes_context=True)
def thread(context, work):
    """Show the comments on a work in place, with a form to add one."""
    from social import access, privacy  # noqa: PLC0415

    request = context["request"]
    comments = access.visible_comments(request.user, work).select_related("author")
    return {
        "work": work,
        "comments": list(comments[:30]),
        "audiences": privacy.comment_choices(request.user),
        "next": request.get_full_path(),
        "csrf_token": context.get("csrf_token"),
    }


@register.filter
def review(text):
    """Render a review with the small safe Markdown subset."""
    return richtext.render(text)


@register.filter
def rating_stars(value, user):
    """Return a 0.5 to 5 rating on the user's chosen scale (stars on the 5 scale)."""
    if value is None:
        return ""
    scale = getattr(user, "rating_scale", formatters.FIVE)
    score = float(value) * 2
    if scale == formatters.FIVE:
        return formatters.stars(score)
    return formatters.display(score, scale)


@register.filter
def opinion_input(value, user):
    """Return the rating input value for a 0.5 to 5 rating."""
    if value in (None, ""):
        return ""
    return formatters.typed_text(value * 2, getattr(user, "rating_scale", None))


@register.filter
def stars(value):
    """Return a star string for a rating of 0.5 to 5."""
    if value is None:
        return ""
    full = int(value)
    half = chr(0xBD) if value - full >= HALF else ""
    return chr(0x2605) * full + half
