"""Template helpers for the ledger sections inside Settings."""

from django import template

from ownership import reshelf

register = template.Library()


@register.simple_tag
def reshelf_count(user):
    """How many owned, never-started games sit in Planning."""
    return reshelf.candidates(user).count()
