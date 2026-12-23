"""Render a user's public stylesheet, re-checked on every request."""

from django import template
from django.utils.safestring import mark_safe

from ledger import navigation
from social import privacy
from users import stylesheet

register = template.Library()


@register.filter
def publishes(user, key):
    """Return True when a stranger may see this section of the user's pages."""
    return bool(user) and privacy.publishes(user, key)


@register.filter
def publishes_list(user, media_type):
    """Return True when a stranger should be offered this list: shown and not empty."""
    if not publishes(user, "game" if media_type == "game" else "media"):
        return False
    return navigation.offers_list(user, media_type)


@register.filter
def profile_css(user):
    """Return the scoped CSS, or "" when there is none or it no longer passes."""
    try:
        css = stylesheet.scope(getattr(user, "public_css", ""))
    except ValueError:
        return ""
    # Safe: the sanitiser rejects "<", so the style element cannot be closed.
    return mark_safe(css)  # noqa: S308
