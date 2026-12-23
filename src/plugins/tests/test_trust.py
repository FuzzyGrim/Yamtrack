"""Signatures, installing from a zip and the server side fetch allowlist."""

import io
import json
import tempfile
import zipfile
from pathlib import Path
from unittest import mock

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse

from plugins import host, install, signing
from plugins.manifest import Manifest


def make(base, **manifest):
    """Write a small plugin folder."""
    folder = Path(base) / "demo"
    folder.mkdir()
    data = {"id": "demo", "version": "1.0.0", "entry": "run.py", **manifest}
    (folder / "manifest.json").write_text(json.dumps(data))
    (folder / "run.py").write_text("#!/usr/bin/env python3\n")
    return folder


def zipped(folder):
    """Return the folder as zip bytes."""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for path in folder.iterdir():
            archive.write(path, path.name)
    return buffer.getvalue()


class TrustTests(TestCase):
    """What may be installed, run and fetched."""

    def setUp(self):
        """Create an administrator, a key pair and a temp folder."""
        self.user = get_user_model().objects.create_superuser("t", password="x")  # noqa: S106
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.private, self.public = signing.keygen()

    def test_signature_covers_every_file(self):
        """Any change after signing breaks it, as does another key."""
        folder = make(self.tmp.name)
        signing.sign(folder, self.private)
        self.assertTrue(signing.verify(folder, [self.public]))
        self.assertFalse(signing.verify(folder, [signing.keygen()[1]]))
        (folder / "run.py").write_text("changed")
        self.assertFalse(signing.verify(folder, [self.public]))
        with (
            override_settings(ML_PLUGIN_KEYS=[self.public]),
            self.assertRaises(host.PluginError),
        ):
            host.run(self.user, Manifest(folder), "describe")

    def test_install(self):
        """Only a signed zip with safe paths lands in the plugin folder."""
        folder = make(self.tmp.name)
        unsigned = zipped(folder)
        signing.sign(folder, self.private)
        target = Path(self.tmp.name) / "installed"
        with override_settings(ML_PLUGIN_DIR=str(target), ML_PLUGIN_KEYS=[self.public]):
            with self.assertRaises(install.InstallError):
                install.install_zip(unsigned)
            buffer = io.BytesIO()
            with zipfile.ZipFile(buffer, "w") as archive:
                archive.writestr("../escape", "x")
            with self.assertRaises(install.InstallError):
                install.install_zip(buffer.getvalue())
            self.assertEqual(install.install_zip(zipped(folder)).id, "demo")
            with mock.patch.object(install, "download", return_value=zipped(folder)):
                self.client.force_login(self.user)
                self.client.post(reverse("ml_plugins"), {"url": "https://x/p.zip"})
            page = self.client.get(reverse("ml_plugins"))
        self.assertContains(page, ", signed")
        self.assertFalse((Path(self.tmp.name) / "escape").exists())
        with self.assertRaises(install.InstallError):
            install.download("http://example.org/p.zip")

    def test_fetch_allowlist(self):
        """Only https to a declared, server allowed host, without redirects."""
        manifest = Manifest(
            make(self.tmp.name, permissions={"network": ["api.example.org"]})
        )
        with self.assertRaises(host.PluginError):
            host.check_trust(self.user, manifest)
        with override_settings(ML_PLUGIN_NETWORK=["api.example.org"]):
            with self.assertRaises(host.PluginError):
                host.check_trust(self.user, manifest)  # not yet approved
            host.approve(self.user, manifest, [])
            host.check_trust(self.user, manifest)
        get = mock.Mock()
        get.return_value.status_code = 200
        get.return_value.iter_content.return_value = iter([b"ok"])
        reply = host.fetch(
            self.user, manifest, {"url": "https://api.example.org/a"}, get
        )
        self.assertEqual(reply["body"], "ok")
        self.assertFalse(get.call_args.kwargs["allow_redirects"])
        for url in (
            "http://api.example.org/a",
            "https://evil.org/a",
            "https://evil.org\\@api.example.org/a",
            "https://user@api.example.org/a",
            "https://api.example.org:8443/a",
        ):
            with self.subTest(url=url), self.assertRaises(host.PluginError):
                host.fetch(self.user, manifest, {"url": url}, get)
        self.assertEqual(get.call_count, 1)

    def test_fetch_rounds(self):
        """A plugin asks, the server fetches, the plugin gets the reply."""
        manifest = Manifest(
            make(self.tmp.name, permissions={"network": ["api.example.org"]})
        )
        host.approve(self.user, manifest, [])
        with (
            override_settings(ML_PLUGIN_NETWORK=["api.example.org"]),
            mock.patch.object(
                host,
                "_call",
                side_effect=[{"fetch": [{"url": "u"}]}, {"done": True}],
            ) as call,
            mock.patch.object(host, "fetch", return_value={"body": "b"}),
        ):
            self.assertEqual(host.run(self.user, manifest, "go"), {"done": True})
        self.assertEqual(call.call_args.args[3], {"fetched": [{"body": "b"}]})
