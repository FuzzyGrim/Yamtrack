"""Send one URL's methods to their own views."""

from django.contrib.auth.decorators import login_not_required
from django.http import HttpResponseNotAllowed
from django.views.decorators.csrf import csrf_exempt


def by_method(**views):
    """Return a view calling views[request.method], else 405.

    CSRF is left to requires_scope, which checks it for session callers only.
    """

    @login_not_required
    @csrf_exempt
    def dispatch(request, *args, **kwargs):
        view = views.get(request.method)
        if view is None:
            return HttpResponseNotAllowed(sorted(views))
        return view(request, *args, **kwargs)

    return dispatch
