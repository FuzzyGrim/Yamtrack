"""The plugin catalogue: what is installed on the server and what you allowed."""

import json
from pathlib import Path

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render
from django.views.decorators.http import require_http_methods

from plugins import host, install, signing
from plugins.manifest import ID, Manifest, ManifestError


def catalogue(user):
    """Return every plugin folder under ML_PLUGIN_DIR with this user's grant."""
    root = Path(settings.ML_PLUGIN_DIR) if settings.ML_PLUGIN_DIR else None
    if root is None or not root.is_dir():
        return []
    rows = []
    for folder in sorted(
        p for p in root.iterdir() if p.is_dir() and not p.name.startswith(".")
    ):
        try:
            manifest = Manifest(folder)
        except ManifestError as e:
            rows.append({"id": folder.name, "error": str(e)})
            continue
        rows.append(
            {
                "id": manifest.id,
                "version": manifest.version,
                "description": manifest.description,
                "network": manifest.network,
                "credentials": manifest.credentials,
                "approved": bool(host.granted(user, manifest)),
                "signed": signing.verify(folder, settings.ML_PLUGIN_KEYS),
            }
        )
    return rows


def offered(installed):
    """Return (plugins listed by the configured catalogue, error text)."""
    try:
        listed = json.loads(install.download(settings.ML_PLUGIN_CATALOGUE))
    except (install.InstallError, ValueError) as e:
        return [], f"The catalogue could not be read: {e}"
    have = {row["id"]: row.get("version") for row in installed}
    rows = []
    for entry in listed if isinstance(listed, list) else []:
        if not isinstance(entry, dict):
            continue
        plugin_id, url = str(entry.get("id", "")), str(entry.get("url", ""))
        version = str(entry.get("version", ""))
        if not ID.match(plugin_id) or not url.startswith("https://"):
            continue
        rows.append(
            {
                "id": plugin_id,
                "version": version,
                "url": url,
                "name": str(entry.get("name") or plugin_id)[:80],
                "description": str(entry.get("description") or "")[:300],
                "installed": have.get(plugin_id),
            }
        )
    return rows, ""


@login_required
@require_http_methods(["GET", "POST"])
def plugin_list(request):
    """Show the installed plugins; an administrator can install a signed one.

    Approving and running stay on the command line.
    """
    if request.method == "POST":
        if not request.user.is_superuser:
            messages.error(request, "Only an administrator can install plugins.")
        else:
            try:
                url = request.POST.get("url", "").strip()
                manifest = install.install_zip(install.download(url))
            except install.InstallError as e:
                messages.error(request, f"Not installed: {e}")
            else:
                messages.success(
                    request, f"Installed {manifest.id} {manifest.version}."
                )
        return redirect("ml_plugins")
    context = {"rows": catalogue(request.user), "folder": settings.ML_PLUGIN_DIR}
    context["has_catalogue"] = bool(settings.ML_PLUGIN_CATALOGUE)
    # asked for only on demand, so the page never waits on the network by itself
    if settings.ML_PLUGIN_CATALOGUE and "browse" in request.GET:
        context["offered"], context["error"] = offered(context["rows"])
        context["browsing"] = True
    return render(request, "plugins/list.html", context)
