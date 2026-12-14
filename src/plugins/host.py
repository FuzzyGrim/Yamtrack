"""Run a plugin as a separate process in a sandbox with no network or secrets.

Isolation per ADR-7: bubblewrap with every namespace unshared (so no network),
a read-only plugin folder, a writable scratch folder, a cleared environment,
CPU, memory, file size and wall-clock limits, and credentials only after the
user approved that exact version and field. A manifest that asks for network
access is refused: egress filtering needs a container backend that does not
exist yet.
"""

import json
import resource
import shutil
import subprocess
import tempfile

from django.conf import settings
from django.utils import timezone

from plugins.manifest import Manifest
from plugins.models import PluginAudit, PluginGrant

MAX_OUTPUT = 1_000_000
READ_ONLY = ("/usr", "/bin", "/sbin", "/lib", "/lib64")


class PluginError(Exception):
    """A refusal or a failure while running a plugin."""


def audit(user, manifest, action, detail=""):
    """Append an audit row."""
    PluginAudit.objects.create(
        user=user,
        plugin_id=manifest.id,
        version=manifest.version,
        action=action,
        detail=detail[:500],
    )


def approve(user, manifest, fields):
    """Record the user's approval of this version and these credential fields."""
    extra = set(fields) - set(manifest.credentials)
    if extra:
        msg = f"Plugin did not declare: {sorted(extra)}"
        raise PluginError(msg)
    grant = PluginGrant.objects.create(
        user=user,
        plugin_id=manifest.id,
        version=manifest.version,
        fields=sorted(fields),
    )
    audit(user, manifest, "approve", ",".join(sorted(fields)))
    return grant


def revoke(user, manifest):
    """Revoke every open grant for this plugin."""
    count = PluginGrant.objects.filter(
        user=user, plugin_id=manifest.id, revoked_at=None
    ).update(revoked_at=timezone.now())
    audit(user, manifest, "revoke", str(count))
    return count


def granted(user, manifest):
    """Credential fields the user approved for exactly this version."""
    rows = PluginGrant.objects.filter(
        user=user, plugin_id=manifest.id, version=manifest.version, revoked_at=None
    )
    return {f for row in rows for f in row.fields}


def sandbox(manifest, scratch):
    """Return the command prefix that isolates the plugin, or raise PluginError."""
    bwrap = shutil.which("bwrap")
    if bwrap is None:
        msg = "No sandbox: install bubblewrap on the host running MediaLedger"
        raise PluginError(msg)
    cmd = [bwrap, "--unshare-all", "--die-with-parent", "--new-session", "--clearenv"]
    for path in READ_ONLY:
        cmd += ["--ro-bind-try", path, path]
    cmd += ["--ro-bind", str(manifest.dir), "/plugin", "--bind", scratch, "/scratch"]
    cmd += ["--proc", "/proc", "--dev", "/dev", "--chdir", "/scratch"]
    cmd += ["--setenv", "PATH", "/usr/bin:/bin", "--setenv", "HOME", "/scratch"]
    return [*cmd, "/plugin/" + manifest.entry.relative_to(manifest.dir).as_posix()]


def _limits(manifest):
    cpu = manifest.limits["cpu_seconds"]
    mem = manifest.limits["memory_mb"] * 1024 * 1024

    def apply():
        resource.setrlimit(resource.RLIMIT_CPU, (cpu, cpu))
        resource.setrlimit(resource.RLIMIT_AS, (mem, mem))
        resource.setrlimit(resource.RLIMIT_FSIZE, (50_000_000, 50_000_000))

    return apply


def run(user, manifest, method, params=None, credentials=None):
    """Call a plugin method. Credentials are passed on stdin only if approved."""
    if manifest.network:
        audit(user, manifest, "refuse", "network access declared")
        msg = "Plugins that need network access are not supported yet"
        raise PluginError(msg)
    allowed = granted(user, manifest)
    wanted = dict(credentials or {})
    if set(wanted) - allowed:
        audit(user, manifest, "refuse", "credential not approved")
        msg = "Credential not approved for this plugin version"
        raise PluginError(msg)
    payload = json.dumps(
        {"method": method, "params": params or {}, "credentials": wanted}
    )
    with tempfile.TemporaryDirectory(
        prefix="mlplugin-", dir=settings.PLUGIN_SCRATCH
    ) as scratch:
        try:
            done = subprocess.run(  # noqa: S603
                sandbox(manifest, scratch),
                input=payload,
                capture_output=True,
                text=True,
                timeout=manifest.limits["timeout"],
                preexec_fn=_limits(manifest),
                check=False,
            )
        except subprocess.TimeoutExpired as e:
            audit(user, manifest, "timeout", method)
            msg = "Plugin timed out"
            raise PluginError(msg) from e
    return _result(user, manifest, method, done)


def _result(user, manifest, method, done):
    if done.returncode != 0 or len(done.stdout) > MAX_OUTPUT:
        audit(user, manifest, "fail", f"{method} exit {done.returncode}")
        msg = f"Plugin failed (exit {done.returncode})"
        raise PluginError(msg)
    try:
        data = json.loads(done.stdout)
    except ValueError as e:
        audit(user, manifest, "fail", f"{method} bad output")
        msg = "Plugin output was not JSON"
        raise PluginError(msg) from e
    audit(user, manifest, "run", method)
    return data


def check_manifest(directory):
    """Validate a plugin folder (for the command line)."""
    return Manifest(directory)
