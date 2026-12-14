"""Template helpers for the ledger sections inside Settings."""

from django import template

from ledger.models import BackupRun
from ownership import reshelf

register = template.Library()


@register.simple_tag
def reshelf_count(user):
    """How many owned, never-started games sit in Planning."""
    return reshelf.candidates(user).count()


@register.simple_tag
def backup_runs():
    """Return the most recent backup runs, newest first."""
    return list(BackupRun.objects.all()[:5])
