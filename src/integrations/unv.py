"""Provider API keys from an UnENVerse vault, read only.

Set UNV_URL, UNV_TOKEN_FILE, UNV_PROJECT and UNV_ENTRIES to use it. Only the
entries listed in UNV_ENTRIES are kept, in memory; bundles are ignored.
"""

import ipaddress
import logging
import threading
import time
from pathlib import Path
from urllib.parse import urlsplit

import requests
from decouple import config

logger = logging.getLogger(__name__)

TTL = 300  # seconds a fetched set of values is reused
RETRY = 60  # seconds to wait after a failure
TIMEOUT = 3  # seconds; a page may be waiting


class VaultError(Exception):
    """A reason, safe to log, why the vault gave no values."""

    def __init__(self, reason, wait=RETRY, *, refused=False):
        """Keep the reason, how long to stay away, and whether access is gone."""
        super().__init__(reason)
        self.wait = wait
        self.refused = refused


def parse_entries(text):
    """Turn "SETTING=Provider[:field],..." into {setting: (provider, field)}."""
    wanted = {}
    for item in text.split(","):
        name, _sep, source = item.partition("=")
        provider, _sep, field = source.partition(":")
        if name.strip() and provider.strip():
            wanted[name.strip()] = (provider.strip(), field.strip() or "api_key")
    return wanted


def is_safe_url(url):
    """Allow https, or http that stays on this machine or a private network."""
    parts = urlsplit(url)
    host = parts.hostname or ""
    if parts.scheme == "https":
        return bool(host)
    if parts.scheme != "http" or not host:
        return False
    if config("UNV_ALLOW_HTTP", default="") == "1":
        return True
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        # A name without a dot is a container or LAN name.
        return "." not in host or host == "host.docker.internal"
    return address.is_loopback or address.is_private


def _field(entry, field):
    """Return a top-level field of an entry, or the extra variable of that name."""
    value = entry.get(field)
    if value is None:
        value = next(
            (
                var.get("value")
                for var in entry.get("extra_vars") or []
                if var.get("key") == field
            ),
            None,
        )
    return value if isinstance(value, str) else ""


class UnvSource:
    """Keys read from the vault and cached in memory."""

    label = "UnENVerse"

    def __init__(self):
        """Start with nothing fetched and no session."""
        self._values = {}
        self._session_token = ""
        self._fetched_for = None
        self._next = 0.0
        self._lock = threading.Lock()

    def values(self):
        """Return {setting name: value}; empty when off or unavailable."""
        setup = (
            config("UNV_URL", default="").rstrip("/"),
            config("UNV_TOKEN_FILE", default=""),
            config("UNV_PROJECT", default=""),
            config("UNV_ENTRIES", default=""),
        )
        if not all(setup):
            return {}
        # One thread fetches; the others keep using what is already there.
        if not self._lock.acquire(blocking=False):
            return dict(self._values)
        try:
            if setup != self._fetched_for or time.monotonic() >= self._next:
                self._refresh(setup)
            return dict(self._values)
        finally:
            self._lock.release()

    def _refresh(self, setup):
        url, token_file, project, entries = setup
        if setup != self._fetched_for:
            self._session_token = ""
            self._values = {}
        self._fetched_for = setup
        wait = TTL
        try:
            self._values = self._fetch(url, token_file, project, parse_entries(entries))
        except VaultError as error:
            logger.warning("UnENVerse: %s", error)
            wait = error.wait
            if error.refused:  # revoked access must take the keys away
                self._values = {}
        except Exception as error:  # noqa: BLE001 - the vault must never break a page
            # Only the type: a message could quote what the server sent.
            # The last good values stay, so one slow answer drops no key.
            logger.warning("UnENVerse: %s", type(error).__name__)
            wait = RETRY
        self._next = time.monotonic() + wait

    def _fetch(self, url, token_file, project, wanted):
        if not is_safe_url(url):
            reason = "UNV_URL must use https (or set UNV_ALLOW_HTTP=1)"
            raise VaultError(reason)
        with requests.Session() as http:
            # A proxy from the environment must not see a plain http request.
            http.trust_env = url.startswith("https")
            params = {
                "project": project,
                "providers": ",".join(sorted({p for p, _f in wanted.values()})),
            }
            for attempt in (1, 2):
                if not self._session_token:
                    self._sign_in(http, url, token_file)
                response = http.get(
                    f"{url}/api/vault/entries",
                    params=params,
                    headers={"Authorization": f"Bearer {self._session_token}"},
                    timeout=TIMEOUT,
                    allow_redirects=False,
                )
                if response.status_code != requests.codes.unauthorized:
                    break
                self._session_token = ""
                if attempt == 2:  # noqa: PLR2004
                    break
            entries = self._body(response)["entries"]

        found = {}
        for name, (provider, field) in wanted.items():
            matches = [
                entry
                for entry in entries
                if entry.get("provider") == provider
                and entry.get("secretType") != "bundle"
            ]
            if len(matches) != 1:
                logger.warning(
                    "UnENVerse: %s entries for %s, expected one", len(matches), name
                )
                continue
            value = _field(matches[0], field)
            if name == "HARDCOVER_API" and value and not value.startswith("Bearer "):
                value = f"Bearer {value}"
            found[name] = value
        return found

    def _sign_in(self, http, url, token_file):
        # A relative name is looked up under /run/secrets, as for NAME_FILE.
        token = Path("/run/secrets", token_file).read_text(encoding="utf-8").strip()
        response = http.post(
            f"{url}/api/auth",
            json={"token": token},
            timeout=TIMEOUT,
            allow_redirects=False,
        )
        self._session_token = self._body(response)["token"]

    def _body(self, response):
        status = response.status_code
        if status == requests.codes.ok:
            return response.json()
        if status == requests.codes.too_many_requests:
            after = response.headers.get("Retry-After", "")
            wait = int(after) if after.isdigit() else RETRY
            reason = "rate limited"
            raise VaultError(reason, wait)
        if status == requests.codes.unavailable:
            reason = "vault is locked"
            raise VaultError(reason)
        reason = f"server answered {status}"
        refused = status in (requests.codes.unauthorized, requests.codes.forbidden)
        raise VaultError(reason, refused=refused)
