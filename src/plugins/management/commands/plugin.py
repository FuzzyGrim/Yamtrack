"""Check, approve, revoke, run, audit and sign plugins; JSON envelope like ml."""

import json
from pathlib import Path

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError

from plugins import host, signing
from plugins.manifest import Manifest, ManifestError
from plugins.models import PluginAudit

ACTIONS = ("check", "approve", "revoke", "run", "audit", "keygen", "sign")


class Command(BaseCommand):
    """Manage out-of-process plugins."""

    help = "plugin check|approve|revoke|run|audit FOLDER --user U, keygen, sign"

    def add_arguments(self, parser):
        """Add options."""
        parser.add_argument("action", choices=ACTIONS)
        parser.add_argument("folder", nargs="?", default="")
        parser.add_argument("--user", default="")
        parser.add_argument("--key-file", default="")
        parser.add_argument("--field", action="append", default=[])
        parser.add_argument("--method", default="describe")
        parser.add_argument("--params", default="{}")
        parser.add_argument("--yes", action="store_true")

    def _out(self, action, data, *, ok=True):
        self.stdout.write(json.dumps({"ok": ok, "command": action, "data": data}))

    def handle(self, *args, **o):  # noqa: ARG002
        """Run one action."""
        action = o["action"]
        if action == "keygen":
            private, public = signing.keygen()
            return self._out(action, {"private": private, "public": public})
        if action == "sign":
            signing.sign(o["folder"], Path(o["key_file"]).read_text().strip())
            return self._out(action, {"signed": o["folder"]})
        user = get_user_model().objects.filter(username=o["user"]).first()
        if user is None:
            msg = "User not found"
            raise CommandError(msg, returncode=3)
        try:
            self._run(action, user, o)
        except (ManifestError, host.PluginError) as e:
            self._out(action, {"error": str(e)}, ok=False)
            raise CommandError(str(e), returncode=10) from e

    def _run(self, action, user, o):
        if action == "audit":
            rows = PluginAudit.objects.filter(user=user)[:50]
            data = [
                [r.created_at.isoformat(), r.plugin_id, r.version, r.action, r.detail]
                for r in rows
            ]
            return self._out(action, data)
        manifest = Manifest(o["folder"])
        if action == "check":
            data = {
                "id": manifest.id,
                "version": manifest.version,
                "network": manifest.network,
                "credentials": manifest.credentials,
                "limits": manifest.limits,
                "granted": sorted(host.granted(user, manifest)),
            }
        elif action == "approve":
            if not o["yes"]:
                msg = "Approving hands over credentials: add --yes"
                raise CommandError(msg, returncode=8)
            data = {"grant": host.approve(user, manifest, o["field"]).id}
        elif action == "revoke":
            data = {"revoked": host.revoke(user, manifest)}
        else:
            data = host.run(user, manifest, o["method"], json.loads(o["params"]))
        return self._out(action, data)
