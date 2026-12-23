"""Template helpers for the music pages."""

from django import template
from django.urls import reverse
from django.utils.html import format_html, format_html_join

from catalog.normalize import fold_text
from listens import entities
from listens.models import Artist

register = template.Library()
CLASS = "hover:underline"


def _owner(context):
    """Return whose music this is: the page owner, else the signed-in user."""
    return context.get("owner") or context["user"]


def _lookup(context, keys):
    """Return {key: Artist pk}, remembering answers for the rest of this render."""
    memo = context.render_context.setdefault(artist_links, {})
    missing = [k for k in keys if k not in memo]
    if missing:
        found = Artist.objects.filter(user=_owner(context), key__in=missing)
        memo.update({a.key: a.pk for a in found})
        memo.update({k: None for k in missing if k not in memo})
    return memo


@register.simple_tag(takes_context=True)
def artist_links(context, credit):
    """Show a credit as one link per artist: "A, B" not one link for "A • B".

    credit is a string such as "A • B" or "A; B", or Artist rows (an album's artists).
    A name with no artist page yet stays plain text.
    """
    if isinstance(credit, str):
        names = entities.split_artists(credit)
        keys = [fold_text(n)[:300] for n in names]
    else:
        rows = list(credit)
        names, keys = [a.name for a in rows], [a.key for a in rows]
    memo = _lookup(context, keys)
    username = _owner(context).username
    parts = []
    for name, key in zip(names, keys, strict=True):
        pk = memo.get(key)
        if pk is None:
            parts.append((name, "", ""))
        else:
            link = reverse("ml_artist_page", args=[username, pk])
            parts.append((name, link, CLASS))
    return format_html_join(
        ", ",
        "{}",
        (
            (format_html('<a class="{}" href="{}">{}</a>', c, u, n) if u else n,)
            for n, u, c in parts
        ),
    )
