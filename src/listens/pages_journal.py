"""Journal actions for music: remove a day of listens or one comment."""

from datetime import datetime, time

from django.contrib.auth.decorators import login_required
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.views.decorators.http import require_http_methods

from listens.models import Listen, Note, Take
from listens.views import _own


@login_required
@require_http_methods(["DELETE"])
def day_delete(request, username, day):
    """Remove one day of listens from the journal (they are soft-deleted)."""
    _own(request, username)
    try:
        date = datetime.strptime(day, "%Y-%m-%d").date()  # noqa: DTZ007
    except ValueError as err:
        raise Http404 from err
    zone = timezone.get_current_timezone()
    start = timezone.make_aware(datetime.combine(date, time.min), zone)
    end = timezone.make_aware(datetime.combine(date, time.max), zone)
    Listen.objects.filter(
        user=request.user, deleted_at=None, listened_at__range=(start, end)
    ).update(deleted_at=timezone.now())
    return HttpResponse()


@login_required
@require_http_methods(["DELETE"])
def take_remove(request, username, pk):
    """Delete one of your takes (rating and text) on an artist, album or song."""
    _own(request, username)
    get_object_or_404(Take, pk=pk, user=request.user).delete()
    return HttpResponse()


@login_required
@require_http_methods(["DELETE"])
def note_remove(request, username, pk):
    """Delete one of your song comments from the journal."""
    _own(request, username)
    get_object_or_404(Note, pk=pk, user=request.user).delete()
    return HttpResponse()
