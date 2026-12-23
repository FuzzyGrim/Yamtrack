"""Pages for the rip queue and the catch-up list."""

from django.contrib.auth.decorators import login_required
from django.shortcuts import render

from ledger import queues


@login_required
def rip_queue(request):
    """Discs you own that are not on a server."""
    return render(
        request, "ledger/rip_queue.html", {"rows": queues.rip_queue(request.user)}
    )


@login_required
def catch_up(request):
    """Show new releases in franchises you follow."""
    return render(
        request,
        "ledger/catch_up.html",
        {
            "works": queues.catch_up(request.user),
            "seasons": queues.new_episodes(request.user),
        },
    )
