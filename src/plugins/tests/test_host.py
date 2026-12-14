"""Manifests, approvals and the sandboxed run."""

import json
import shutil
import stat
import subprocess
import tempfile
from pathlib import Path

from django.contrib.auth import get_user_model
from django.test import TestCase

from plugins import host
from plugins.manifest import Manifest, ManifestError
from plugins.models import PluginAudit

SCRIPT = """#!/usr/bin/env python3
import json, os, socket, sys
req = json.load(sys.stdin)
out = {"method": req["method"], "credentials": req["credentials"]}
out["env"] = sorted(os.environ)
try:
    socket.create_connection(("1.1.1.1", 53), timeout=2)
    out["network"] = True
except OSError:
    out["network"] = False
out["sees_home"] = os.path.exists("/home")
print(json.dumps(out))
"""


def sandbox_works():
    """Return True when bubblewrap starts with every namespace unshared."""
    path = shutil.which("bwrap")
    if not path:
        return False
    binds = ["--ro-bind", "/usr", "/usr"]
    for extra in ("/lib64", "/lib", "/bin"):
        binds += ["--ro-bind-try", extra, extra]
    done = subprocess.run(  # noqa: S603
        [
            path,
            "--unshare-all",
            "--ro-bind",
            "/usr",
            "/usr",
            "--ro-bind-try",
            "/lib64",
            "/lib64",
            "--ro-bind-try",
            "/lib",
            "/lib",
            "--ro-bind-try",
            "/bin",
            "/bin",
            "/usr/bin/true",
        ],
        capture_output=True,
        check=False,
    )
    return done.returncode == 0


def make_plugin(base, **manifest):
    """Write a plugin folder and return its path."""
    folder = Path(base) / "demo"
    folder.mkdir()
    data = {"id": "demo", "version": "1.0.0", "entry": "run.py", **manifest}
    (folder / "manifest.json").write_text(json.dumps(data))
    entry = folder / "run.py"
    entry.write_text(SCRIPT)
    entry.chmod(entry.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return folder


class HostTests(TestCase):
    """Policy checks that need no sandbox, then the sandbox itself."""

    def setUp(self):
        """Create a user and a temp plugin folder."""
        self.user = get_user_model().objects.create_user("p", password="x")  # noqa: S106
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def test_manifest_validation(self):
        """Bad ids, path escapes and silly limits are rejected."""
        folder = make_plugin(self.tmp.name, permissions={"credentials": ["api_key"]})
        self.assertEqual(Manifest(folder).credentials, ["api_key"])
        data = json.loads((folder / "manifest.json").read_text())
        for patch in (
            {"id": "Bad Id"},
            {"entry": "../x.py"},
            {"limits": {"memory_mb": 99999}},
        ):
            (folder / "manifest.json").write_text(json.dumps({**data, **patch}))
            with self.assertRaises(ManifestError):
                Manifest(folder)

    def test_network_manifest_refused(self):
        """A plugin asking for the network is refused and audited."""
        manifest = Manifest(
            make_plugin(self.tmp.name, permissions={"network": ["api.example"]})
        )
        with self.assertRaises(host.PluginError):
            host.run(self.user, manifest, "describe")
        self.assertTrue(PluginAudit.objects.filter(action="refuse").exists())

    def test_credentials_need_exact_approval(self):
        """Undeclared fields cannot be approved; unapproved ones are not handed over."""
        manifest = Manifest(
            make_plugin(self.tmp.name, permissions={"credentials": ["api_key"]})
        )
        with self.assertRaises(host.PluginError):
            host.approve(self.user, manifest, ["other"])
        with self.assertRaises(host.PluginError):
            host.run(self.user, manifest, "describe", credentials={"api_key": "k"})
        host.approve(self.user, manifest, ["api_key"])
        self.assertEqual(host.granted(self.user, manifest), {"api_key"})
        host.revoke(self.user, manifest)
        self.assertEqual(host.granted(self.user, manifest), set())

    def test_new_version_needs_new_approval(self):
        """An approval does not carry over to another version."""
        folder = make_plugin(self.tmp.name, permissions={"credentials": ["api_key"]})
        host.approve(self.user, Manifest(folder), ["api_key"])
        data = json.loads((folder / "manifest.json").read_text())
        (folder / "manifest.json").write_text(json.dumps({**data, "version": "1.0.1"}))
        self.assertEqual(host.granted(self.user, Manifest(folder)), set())

    def test_sandboxed_run(self):
        """No network, no inherited environment, credential only after approval."""
        if not sandbox_works():
            self.skipTest("bubblewrap is not usable here")
        manifest = Manifest(
            make_plugin(self.tmp.name, permissions={"credentials": ["api_key"]})
        )
        host.approve(self.user, manifest, ["api_key"])
        out = host.run(self.user, manifest, "describe", credentials={"api_key": "k"})
        self.assertFalse(out["network"])
        self.assertFalse(out["sees_home"])
        self.assertEqual(out["credentials"], {"api_key": "k"})
        self.assertLessEqual(
            set(out["env"]), {"PATH", "HOME", "PWD", "SHLVL", "_", "LC_CTYPE"}
        )
        self.assertTrue(PluginAudit.objects.filter(action="run").exists())
