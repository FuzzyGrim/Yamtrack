"""Plugin manifests: what a plugin declares it needs."""

import json
import re
from pathlib import Path

ID = re.compile(r"^[a-z][a-z0-9_-]{1,40}$")
VERSION = re.compile(r"^\d+\.\d+\.\d+$")
FIELD = re.compile(r"^[a-z][a-z0-9_]{0,40}$")
HOST = re.compile(r"^[a-z0-9]([a-z0-9-]*[a-z0-9])?(\.[a-z0-9]([a-z0-9-]*[a-z0-9])?)+$")
LIMITS = {
    "cpu_seconds": (1, 120, 20),
    "memory_mb": (16, 1024, 256),
    "timeout": (1, 300, 30),
}


class ManifestError(Exception):
    """The manifest is missing, malformed or asks for something not allowed."""


class Manifest:
    """A validated plugin manifest bound to its directory."""

    def __init__(self, directory):
        """Read and validate manifest.json in directory."""
        self.dir = Path(directory).resolve()
        try:
            raw = json.loads((self.dir / "manifest.json").read_text())
        except (OSError, ValueError) as e:
            msg = "manifest.json missing or not JSON"
            raise ManifestError(msg) from e
        self.id = raw.get("id", "")
        self.version = raw.get("version", "")
        if not ID.match(self.id) or not VERSION.match(self.version):
            msg = "id or version is invalid"
            raise ManifestError(msg)
        self.description = str(raw.get("description") or "")[:300]
        perms = raw.get("permissions") or {}
        self.network = list(perms.get("network") or [])
        self.credentials = list(perms.get("credentials") or [])
        if not all(isinstance(h, str) and HOST.match(h) for h in self.network):
            msg = "network entries must be host names"
            raise ManifestError(msg)
        if not all(FIELD.match(f) for f in self.credentials):
            msg = "credential field names are invalid"
            raise ManifestError(msg)
        self.entry = self._entry(raw.get("entry", ""))
        self.limits = {k: self._limit(raw, k, *v) for k, v in LIMITS.items()}

    def _entry(self, name):
        path = (self.dir / name).resolve()
        if not name or self.dir not in path.parents or not path.is_file():
            msg = "entry must be a file inside the plugin folder"
            raise ManifestError(msg)
        return path

    @staticmethod
    def _limit(raw, key, low, high, default):
        value = (raw.get("limits") or {}).get(key, default)
        if not isinstance(value, int) or not low <= value <= high:
            msg = f"limit {key} must be {low} to {high}"
            raise ManifestError(msg)
        return value
