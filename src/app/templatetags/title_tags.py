from django import template

from app import title_extras as extras
from app.models import Item

register = template.Library()


@register.inclusion_tag("app/components/title_extras.html", takes_context=True)
def title_extras(context, item, owner):
    """Show the extra blocks of a title page, filtered for whoever is looking."""
    if not isinstance(item, Item):
        return {}
    data = extras.context(owner, context["request"].user, item)
    data["csrf_token"] = context.get("csrf_token")
    return data


@register.filter
def source_tag(entry, field):
    """Say where the number in a field came from: live, import or manual."""
    return extras.source_of(entry, field)
