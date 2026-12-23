"""Admin panel for provider API keys."""

from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.shortcuts import redirect, render
from django.utils.translation import gettext as _
from django.views.decorators.debug import sensitive_post_parameters
from django.views.decorators.http import require_http_methods

from integrations import provider_keys


@sensitive_post_parameters("value")
@require_http_methods(["GET", "POST"])
def keys(request):
    """Show which keys are set and let an admin save or remove them."""
    if not request.user.is_superuser:
        raise PermissionDenied

    if request.method == "POST":
        name = request.POST.get("name")
        if name not in provider_keys.KEYS:
            messages.error(request, _("Unknown key."))
        elif "remove" in request.POST:
            provider_keys.remove(name)
            messages.success(request, _("Key removed."))
        elif value := request.POST.get("value", "").strip():
            provider_keys.save(name, value)
            messages.success(request, _("Key saved."))
        else:
            messages.error(request, _("Enter a value."))
        provider_keys.apply()
        return redirect("provider_keys")

    return render(
        request,
        "integrations/provider_keys.html",
        {"rows": provider_keys.status()},
    )
