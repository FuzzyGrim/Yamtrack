"""Run a plugin as a separate process in a sandbox with no network or secrets.

Isolation per ADR-7: bubblewrap with every namespace unshared (so no network),
a read-only plugin folder, a writable scratch folder, a cleared environment,
CPU, memory, file size and wall-clock limits, and credentials only after the
user approved that exact version and field.

A plugin never gets a socket. One that declares hosts answers with
{"fetch": [{"url": ...}]}, the server makes those requests for it, and only to
hosts that both the manifest and ML_PLUGIN_NETWORK name, then runs it again
with the replies in params["fetched"]. With ML_PLUGIN_KEYS set, a plugin must
also be signed by one of those keys.
"""

import json
import resource
import shutil
import subprocess
import tempfile

import requests
from django.conf import settings
from django.utils import timezone
from urllib3.util import parse_url

from plugins import signing
from plugins.manifest import Manifest
from plugins.models import PluginAudit, PluginGrant

MAX_OUTPUT = 1_000_000
MAX_ROUNDS = 5
MAX_FETCHES = 10
FETCH_TIMEOUT = 15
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


def _refuse(user, manifest, reason, message):
    audit(user, manifest, "refuse", reason)
    raise PluginError(message)


def check_trust(user, manifest):
    """Refuse an unsigned plugin, or hosts the server and the user did not allow."""
    if settings.ML_PLUGIN_KEYS and not signing.verify(
        manifest.dir, settings.ML_PLUGIN_KEYS
    ):
        _refuse(user, manifest, "bad signature", "Plugin is not signed by a known key")
    if not manifest.network:
        return
    if set(manifest.network) - set(settings.ML_PLUGIN_NETWORK):
        _refuse(
            user,
            manifest,
            "host not allowed",
            "ML_PLUGIN_NETWORK does not allow every host this plugin names",
        )
    if not PluginGrant.objects.filter(
        user=user, plugin_id=manifest.id, version=manifest.version, revoked_at=None
    ).exists():
        _refuse(user, manifest, "network not approved", "Approve the plugin first")


def fetch(user, manifest, request, get=requests.get):
    """Make one https GET for a plugin, to a host its manifest names."""
    url = str(request.get("url", "") if isinstance(request, dict) else "")
    try:
        parts = parse_url(url)  # the parser requests itself uses
    except ValueError:
        parts = None
    if (
        parts is None
        or "\\" in url
        or parts.scheme != "https"
        or parts.auth
        or parts.port not in (None, 443)
        or parts.host not in manifest.network
    ):
        _refuse(user, manifest, "bad fetch", "Plugin asked for a disallowed address")
    headers = request.get("headers") or {}
    if not isinstance(headers, dict):
        _refuse(user, manifest, "bad fetch", "Headers must be an object")
    audit(user, manifest, "fetch", parts.host)
    try:
        response = get(
            url,
            headers={str(k): str(v) for k, v in headers.items()},
            timeout=FETCH_TIMEOUT,
            allow_redirects=False,
            stream=True,
        )
        body = b""
        for chunk in response.iter_content(65536):
            body += chunk
            if len(body) > MAX_OUTPUT:
                break
    except requests.RequestException as e:
        msg = f"Could not reach {parts.host}"
        raise PluginError(msg) from e
    if len(body) > MAX_OUTPUT:
        _refuse(user, manifest, "reply too large", "The reply is over 1 MB")
    return {
        "url": url,
        "status": response.status_code,
        "body": body.decode("utf-8", "replace"),
    }


def run(user, manifest, method, params=None, credentials=None):
    """Call a plugin method, making the requests it asks for between runs."""
    check_trust(user, manifest)
    params = dict(params or {})
    for _ in range(MAX_ROUNDS):
        data = _call(user, manifest, method, params, credentials)
        wanted = data.get("fetch") if isinstance(data, dict) else None
        if not (manifest.network and wanted):
            return data
        if not isinstance(wanted, list) or len(wanted) > MAX_FETCHES:
            _refuse(user, manifest, "bad fetch", "Plugin asked for too much")
        params["fetched"] = [
            *params.get("fetched", []),
            *[fetch(user, manifest, request) for request in wanted],
        ]
    msg = "Plugin kept asking for more requests"
    raise PluginError(msg)


def _call(user, manifest, method, params, credentials):
    """Run the plugin once. Credentials are passed on stdin only if approved."""
    allowed = granted(user, manifest)
    wanted = dict(credentials or {})
    if set(wanted) - allowed:
        audit(user, manifest, "refuse", "credential not approved")
        msg = "Credential not approved for this plugin version"
        raise PluginError(msg)
    payload = json.dumps({"method": method, "params": params, "credentials": wanted})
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
