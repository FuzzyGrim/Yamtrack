"""Manage API keys from the shell: apikey create, list, revoke and rotate."""

import json
import re
from datetime import timedelta

from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from apikeys.models import ApiKey
from apikeys.scopes import DEFAULT_SCOPES, SCOPES
from users.models import User

EXPIRES_RE = re.compile(r"^(\d{1,4})d$")
NAME_MAX = 80


def _scopes(text):
    """Split a comma list of scopes and reject unknown ones."""
    scopes = [s.strip() for s in text.split(",") if s.strip()]
    unknown = [s for s in scopes if s not in SCOPES]
    if unknown:
        msg = f"Unknown scope: {', '.join(unknown)}"
        raise CommandError(msg)
    return scopes


def _expiry(text):
    """Turn a value like 90d into a datetime, or None when not given."""
    if text is None:
        return None
    match = EXPIRES_RE.match(text)
    if not match:
        msg = "--expires takes whole days, like 90d"
        raise CommandError(msg)
    return timezone.now() + timedelta(days=int(match.group(1)))


class Command(BaseCommand):
    """Create, list, revoke and rotate API keys."""

    help = "Manage API keys: create, list, revoke, rotate."

    def add_arguments(self, parser):
        """Declare the four subcommands."""
        actions = parser.add_subparsers(dest="action", required=True)
        create = actions.add_parser("create", help="Issue a key")
        create.add_argument("--user", required=True)
        create.add_argument("--name", required=True)
        create.add_argument("--scope", default=",".join(DEFAULT_SCOPES))
        create.add_argument("--expires", help="Whole days, like 90d")
        create.add_argument("--json", dest="as_json", action="store_true")
        listing = actions.add_parser("list", help="List keys, never secrets")
        listing.add_argument("--user")
        listing.add_argument("--json", dest="as_json", action="store_true")
        for name in ("revoke", "rotate"):
            sub = actions.add_parser(name, help=f"{name.title()} a key by key_id")
            sub.add_argument("key_id")
            sub.add_argument("--json", dest="as_json", action="store_true")

    def handle(self, *_args, **options):
        """Dispatch to the chosen subcommand."""
        getattr(self, f"_{options['action']}")(options)

    def _emit(self, opts, command, data, text):
        """Print the JSON envelope or the human text."""
        if opts["as_json"]:
            self.stdout.write(
                json.dumps({"ok": True, "command": command, "data": data})
            )
        else:
            self.stdout.write(text)

    def _user(self, username):
        """Return the user with this username or raise CommandError."""
        user = User.objects.filter(username=username).first()
        if user is None:
            msg = f"No user named {username}"
            raise CommandError(msg)
        return user

    def _key(self, key_id):
        """Return the key with this key_id or raise CommandError."""
        key = ApiKey.objects.select_related("user").filter(key_id=key_id).first()
        if key is None:
            msg = f"No API key {key_id}"
            raise CommandError(msg)
        return key

    def _create(self, opts):
        """Issue a key; the secret appears only in this output."""
        if len(opts["name"]) > NAME_MAX:
            msg = f"--name is longer than {NAME_MAX} characters"
            raise CommandError(msg)
        obj, plaintext = ApiKey.issue(
            self._user(opts["user"]),
            opts["name"],
            _scopes(opts["scope"]),
            _expiry(opts["expires"]),
        )
        self._emit(
            opts,
            "apikey create",
            {"key": plaintext, **obj.as_dict()},
            f"Created {obj.key_id} ({obj.name}). Copy the key now, it is not shown"
            f" again:\n{plaintext}",
        )

    def _list(self, opts):
        """List keys without secrets."""
        keys = list(ApiKey.objects.select_related("user").order_by("id"))
        if opts["user"]:
            user = self._user(opts["user"])
            keys = [k for k in keys if k.user_id == user.pk]
        lines = [
            f"{k.key_id}  {k.name}  {k.user.username}  {','.join(k.scopes)}"
            f"  revoked={k.revoked_at is not None}"
            for k in keys
        ]
        self._emit(
            opts,
            "apikey list",
            {"apikeys": [{**k.as_dict(), "user": k.user.username} for k in keys]},
            "\n".join(lines) or "No API keys.",
        )

    def _revoke(self, opts):
        """Mark a key revoked."""
        key = self._key(opts["key_id"])
        if key.revoked_at is None:
            key.revoked_at = timezone.now()
            key.save(update_fields=["revoked_at"])
        self._emit(opts, "apikey revoke", key.as_dict(), f"Revoked {key.key_id}.")

    def _rotate(self, opts):
        """Revoke a key and issue a new one with the same name, scopes and expiry."""
        old = self._key(opts["key_id"])
        if old.revoked_at is None:
            old.revoked_at = timezone.now()
            old.save(update_fields=["revoked_at"])
        new, plaintext = ApiKey.issue(old.user, old.name, old.scopes, old.expires_at)
        self._emit(
            opts,
            "apikey rotate",
            {"revoked_key_id": old.key_id, "key": plaintext, "apikey": new.as_dict()},
            f"Revoked {old.key_id}, created {new.key_id}. New key, shown"
            f" once:\n{plaintext}",
        )
