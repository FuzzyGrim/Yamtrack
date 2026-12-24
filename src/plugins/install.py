"""Install a signed plugin zip from an https address."""

import io
import ipaddress
import shutil
import socket
import tempfile
import zipfile
from pathlib import Path, PurePosixPath
from urllib.parse import urlparse

import requests
from django.conf import settings

from plugins import signing
from plugins.manifest import Manifest, ManifestError

MAX_ZIP = 5 * 1024 * 1024
MAX_UNPACKED = 20 * 1024 * 1024
MAX_FILES = 200
TIMEOUT = 30
SYMLINK = 0o120000


class InstallError(Exception):
    """Why a plugin was not installed."""


def _require_public(url):
    """Refuse an address that points into this host or its private network."""
    host = urlparse(url).hostname or ""
    try:
        found = {info[4][0] for info in socket.getaddrinfo(host, 443)}
    except (OSError, ValueError):
        return  # unresolvable: the request itself reports the failure
    if any(not ipaddress.ip_address(a).is_global for a in found):
        msg = "The address is not on the public internet"
        raise InstallError(msg)


def download(url, get=requests.get):
    """Return the bytes at an https address, refusing anything large."""
    if not url.startswith("https://"):
        msg = "Only https addresses are allowed"
        raise InstallError(msg)
    _require_public(url)
    try:
        response = get(url, stream=True, timeout=TIMEOUT)
        response.raise_for_status()
        if not response.url.startswith("https://"):
            msg = "The address redirected away from https"
            raise InstallError(msg)
        data = b""
        for chunk in response.iter_content(65536):
            data += chunk
            if len(data) > MAX_ZIP:
                msg = "The download is larger than 5 MB"
                raise InstallError(msg)
    except requests.RequestException as e:
        msg = "The download failed"
        raise InstallError(msg) from e
    return data


def _unpack(data, target):
    """Extract a zip, refusing paths that leave the folder, links and bombs."""
    total = 0
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        members = [m for m in archive.infolist() if not m.is_dir()]
        if len(members) > MAX_FILES:
            msg = "Too many files"
            raise InstallError(msg)
        for member in members:
            path = PurePosixPath(member.filename)
            if (
                path.is_absolute()
                or ".." in path.parts
                or "\\" in member.filename
                or (member.external_attr >> 16) & 0o170000 == SYMLINK
            ):
                msg = f"Unsafe entry {member.filename!r}"
                raise InstallError(msg)
            with archive.open(member) as source:
                body = source.read(MAX_UNPACKED - total + 1)
            total += len(body)
            if total > MAX_UNPACKED:
                msg = "Unpacks to more than 20 MB"
                raise InstallError(msg)
            out = target / Path(*path.parts)
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_bytes(body)


def install_zip(data):
    """Verify a plugin zip and put it in ML_PLUGIN_DIR. Returns its manifest."""
    if not settings.ML_PLUGIN_DIR:
        msg = "Set ML_PLUGIN_DIR first"
        raise InstallError(msg)
    if not settings.ML_PLUGIN_KEYS:
        msg = "Set ML_PLUGIN_KEYS: only signed plugins can be installed"
        raise InstallError(msg)
    root = Path(settings.ML_PLUGIN_DIR)
    try:
        root.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=root, prefix=".incoming-") as tmp:
            folder = Path(tmp) / "plugin"
            folder.mkdir()
            _unpack(data, folder)
            inner = list(folder.iterdir())
            if not (folder / "manifest.json").exists() and len(inner) == 1:
                folder = inner[0]
            if not signing.verify(folder, settings.ML_PLUGIN_KEYS):
                msg = "The signature is missing or not from a trusted key"
                raise InstallError(msg)
            manifest = Manifest(folder)
            manifest.entry.chmod(0o755)
            final = root / manifest.id
            if final.exists():
                shutil.rmtree(final)
            folder.rename(final)
        return Manifest(final)
    except (OSError, zipfile.BadZipFile, ManifestError) as e:
        raise InstallError(str(e)) from e
