"""Music alias rules: "this name is that artist", for past and future listens."""

from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_http_methods

from catalog.normalize import fold_text
from listens import editing
from listens.models import Artist


def add_rule(user, name, target):
    """Make name another name of target; an artist already under it is folded in."""
    name = name.strip()
    other = (
        Artist.objects.filter(user=user, key=fold_text(name)[:300])
        .exclude(pk=target.pk)
        .first()
    )
    if other:
        editing.merge(other, target)
        target.refresh_from_db()
    editing.add_alias(target, name)


@require_http_methods(["GET", "POST"])
def page(request):
    """List the rules; add or remove one."""
    mine = Artist.objects.filter(user=request.user)
    if request.method == "POST":
        name = request.POST.get("name", "").strip()
        try:
            if request.POST.get("remove", "").isdigit():
                editing.delete_alias(
                    get_object_or_404(mine, pk=request.POST["remove"]), name
                )
            else:
                target = mine.filter(
                    name__iexact=request.POST.get("artist", "").strip()
                ).first()
                if target is None:
                    messages.error(request, "Type the artist name exactly.")
                elif name:
                    add_rule(request.user, name, target)
        except editing.EditError as error:
            messages.error(request, str(error))
        return redirect("ml_alias_rules")
    return render(
        request,
        "app/alias_rules.html",
        {"artists": mine.exclude(aliases=[]), "names": mine},
    )
