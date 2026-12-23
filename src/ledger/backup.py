"""Backups: a zip with an export per user and, on SQLite, a copy of the database."""

import sqlite3
import tempfile
import zipfile
from pathlib import Path

from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import connection
from django.utils import timezone

from ledger import crypto
from ledger.jsonl_export import export_jsonl
from ledger.jsonl_import import import_jsonl
from ledger.vault import export_vault

DEFAULT_PARTS = ("db", "exports")


def _add_database(archive):
    """Add a consistent SQLite copy (online backup API) as db.sqlite3."""
    if (
        connection.vendor != "sqlite"
        or not Path(str(connection.settings_dict["NAME"])).is_file()
    ):
        return
    with tempfile.TemporaryDirectory() as tmp:
        copy = Path(tmp) / "db.sqlite3"
        dest = sqlite3.connect(copy)
        with dest:
            connection.connection.backup(dest)
        dest.close()
        archive.write(copy, "db.sqlite3")


def make_backup(directory=None, keep=None, parts=DEFAULT_PARTS):
    """Write medialedger-<time>.zip into the backup directory and prune old ones.

    parts picks what goes in: "db", "exports" (JSONL per user), "vault" (Markdown).
    """
    directory = Path(directory or settings.ML_BACKUP_DIR)
    directory.mkdir(parents=True, exist_ok=True)
    stamp = timezone.now().strftime("%Y%m%d-%H%M%S")
    target = directory / f"medialedger-{stamp}.zip"
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
        for user in get_user_model().objects.order_by("id"):
            if "exports" in parts:
                archive.writestr(
                    f"export/{user.username}.jsonl",
                    "\n".join(export_jsonl(user)) + "\n",
                )
            if "vault" in parts:
                archive.writestr(f"vault/{user.username}.zip", export_vault(user))
        if "db" in parts:
            _add_database(archive)
    keep = settings.ML_BACKUP_KEEP if keep is None else keep
    old = sorted(directory.glob("medialedger-*.zip"))[:-keep] if keep else []
    for path in old:
        path.unlink()
    return target


def restore_user_export(path, username):
    """Import one user's export from a backup zip. Returns created counts.

    An encrypted backup (.enc) is opened with ML_BACKUP_PASSPHRASE.
    """
    user = get_user_model().objects.get(username=username)
    with tempfile.TemporaryDirectory() as tmp:
        if str(path).endswith(".enc"):
            plain = Path(tmp) / "backup.zip"
            crypto.decrypt_file(path, plain, settings.ML_BACKUP_PASSPHRASE)
            path = plain
        with zipfile.ZipFile(path) as archive:
            lines = archive.read(f"export/{username}.jsonl").decode().splitlines()
    return import_jsonl(user, lines)
