"""Backup jobs from a TOML policy file, with checksums and a restore test."""

import hashlib
import io
import json
import os
import shutil
import sqlite3
import subprocess
import tempfile
import time
import tomllib
import zipfile
from datetime import timedelta
from pathlib import Path

import requests
from django.conf import settings
from django.utils import timezone

from ledger import backup, crypto
from ledger.models import BackupRun

PARTS = {"db", "exports", "vault"}
HOOK_TIMEOUT = 3600


def _hook(argv, **fields):
    """Run a user command with {placeholders} filled in. Returns (ok, detail)."""
    cmd = [str(part).format(**fields) for part in argv]
    try:
        done = subprocess.run(  # noqa: S603
            cmd, capture_output=True, text=True, timeout=HOOK_TIMEOUT, check=False
        )
    except (OSError, subprocess.TimeoutExpired) as e:
        return False, f"{cmd[0]}: {type(e).__name__}"
    return done.returncode == 0, f"{cmd[0]} exit {done.returncode}"


def load_jobs(path=None):
    """Return the jobs in the policy file, or one default job from ML_BACKUP_DIR."""
    path = path or settings.ML_BACKUP_POLICY
    if path:
        with Path(path).open("rb") as handle:
            jobs = tomllib.load(handle).get("job", [])
    elif settings.ML_BACKUP_DIR:
        jobs = [{"name": "default", "where": settings.ML_BACKUP_DIR}]
    else:
        jobs = []
    for job in jobs:
        job.setdefault("what", ["db", "exports"])
        unknown = set(job["what"]) - PARTS
        if unknown or not job.get("where") or not job.get("name"):
            msg = f"Bad backup job: {job.get('name')} {sorted(unknown)}"
            raise ValueError(msg)
        url = job.get("upload_url")
        if url and not (url.startswith("https://") and job.get("encrypt")):
            msg = f"Backup job {job['name']}: upload needs https and encrypt = true"
            raise ValueError(msg)
    return jobs


def _sha256(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _sidecar(path):
    return path.with_name(f"{path.name}.sha256")


def restore_test(path):
    """Open a backup the way a restore would. Returns (ok, detail)."""
    path = Path(path)
    sidecar = _sidecar(path)
    if sidecar.exists() and sidecar.read_text().split()[0] != _sha256(path):
        return False, "checksum does not match"
    if path.suffix != ".enc":
        return _check_zip(path)
    with tempfile.TemporaryDirectory() as tmp:
        plain = Path(tmp) / "backup.zip"
        try:
            crypto.decrypt_file(path, plain, settings.ML_BACKUP_PASSPHRASE)
        except ValueError as e:
            return False, str(e)
        return _check_zip(plain)


def _check_zip(path):
    with zipfile.ZipFile(path) as archive:
        bad = archive.testzip()
        if bad:
            return False, f"corrupt member {bad}"
        checked = []
        for name in archive.namelist():
            if name.endswith(".jsonl"):
                for line in archive.read(name).decode().splitlines():
                    json.loads(line)
            elif name.endswith(".zip"):
                inner = zipfile.ZipFile(io.BytesIO(archive.read(name)))
                if inner.testzip():
                    return False, f"corrupt vault {name}"
            elif name == "db.sqlite3":
                with tempfile.TemporaryDirectory() as tmp:
                    copy = Path(tmp) / "db.sqlite3"
                    copy.write_bytes(archive.read(name))
                    conn = sqlite3.connect(copy)
                    result = conn.execute("PRAGMA integrity_check").fetchone()[0]
                    tables = conn.execute(
                        "select count(*) from sqlite_master "
                        "where name = 'ledger_progress'"
                    ).fetchone()[0]
                    conn.close()
                if result != "ok" or not tables:
                    return False, f"database check: {result}, ledger table {tables}"
            checked.append(name)
    return True, f"{len(checked)} members read"


def _copy(job, target):
    """Put the zip and its checksum in the second folder and prune it too."""
    dest = Path(job["copy_to"])
    if job.get("copy_require_mountpoint") and not os.path.ismount(dest):
        msg = f"{dest} is not a mount point"
        raise OSError(msg)
    dest.mkdir(parents=True, exist_ok=True)
    for path in (target, _sidecar(target)):
        shutil.copy2(path, dest / path.name)
    if _sha256(dest / target.name) != _sha256(target):
        msg = f"copy in {dest} does not match"
        raise OSError(msg)
    keep = job.get("copy_keep", job.get("keep"))
    keep = settings.ML_BACKUP_KEEP if keep is None else keep
    _prune(dest, "*.zip.enc" if target.suffix == ".enc" else "*.zip", keep)


def _prune(folder, pattern, keep):
    old = sorted(folder.glob(f"medialedger-{pattern}"))[:-keep] if keep else []
    for path in old:
        path.unlink()
        _sidecar(path).unlink(missing_ok=True)


def _encrypt(job, target):
    """Replace the zip with its encrypted form and prune old encrypted ones."""
    sealed = target.with_name(f"{target.name}.enc")
    try:
        crypto.encrypt_file(target, sealed, settings.ML_BACKUP_PASSPHRASE)
    finally:
        target.unlink()  # never leave a plain copy where an encrypted one was asked
    keep = job.get("keep")
    _prune(
        target.parent,
        "*.zip.enc",
        settings.ML_BACKUP_KEEP if keep is None else keep,
    )
    return sealed


def _upload(job, target):
    """PUT the backup and its checksum to a WebDAV folder, then check the size."""
    # ponytail: old remote copies are not pruned; the server's own rules do that
    auth = None
    if job.get("upload_user"):
        auth = (job["upload_user"], settings.ML_BACKUP_UPLOAD_PASSWORD)
    base = job["upload_url"].rstrip("/")
    for path in (target, _sidecar(target)):
        with path.open("rb") as handle:
            reply = requests.put(
                f"{base}/{path.name}",
                data=handle,
                auth=auth,
                timeout=HOOK_TIMEOUT,
                allow_redirects=False,
            )
        if reply.status_code not in (200, 201, 204):
            msg = f"upload answered {reply.status_code}"
            raise OSError(msg)
    head = requests.head(f"{base}/{target.name}", auth=auth, timeout=60)
    head.raise_for_status()
    if int(head.headers.get("Content-Length", -1)) != target.stat().st_size:
        msg = "the uploaded copy has a different size"
        raise OSError(msg)


def run_job(job):
    """Run one job and record it. Never raises: a failure is stored on the run."""
    start = time.monotonic()
    run = BackupRun(job=job["name"])
    try:
        where = Path(job["where"])
        if job.get("require_mountpoint") and not os.path.ismount(where):
            msg = f"{where} is not a mount point"
            raise OSError(msg)  # noqa: TRY301
        encrypt = job.get("encrypt")
        if encrypt and not settings.ML_BACKUP_PASSPHRASE:
            msg = "ML_BACKUP_PASSPHRASE is not set"
            raise ValueError(msg)  # noqa: TRY301
        # an encrypted job must not prune the plain zips of another job
        keep = 0 if encrypt else job.get("keep")
        target = backup.make_backup(where, keep, tuple(job["what"]))
        if encrypt:
            target = _encrypt(job, target)
        _sidecar(target).write_text(f"{_sha256(target)}  {target.name}\n")
        run.path, run.size, run.ok = str(target), target.stat().st_size, True
        if job.get("verify", True):
            run.verified, run.detail = restore_test(target)
            run.ok = run.verified
        if run.ok and job.get("copy_to"):
            _copy(job, target)
            run.detail = f"{run.detail}; copied to {job['copy_to']}"
        if run.ok and job.get("upload_url"):
            _upload(job, target)
            run.detail = f"{run.detail}; uploaded"
        if run.ok and job.get("after"):
            run.ok, note = _hook(job["after"], path=target, name=job["name"])
            run.detail = f"{run.detail}; after: {note}"
    except (OSError, ValueError, zipfile.BadZipFile, sqlite3.Error) as e:
        run.ok, run.detail = False, f"{type(e).__name__}: {e}"
    run.seconds = round(time.monotonic() - start, 2)
    run.save()
    if not run.ok and job.get("on_failure"):
        _hook(job["on_failure"], name=job["name"], detail=run.detail)
    return run


def run_due(jobs=None, now=None):
    """Run every job whose last good run is older than its every_hours (default 24)."""
    now = now or timezone.now()
    ran = []
    for job in jobs if jobs is not None else load_jobs():
        last = BackupRun.objects.filter(job=job["name"], ok=True).first()
        gap = timedelta(hours=job.get("every_hours", 24))
        if last is None or now - last.created_at >= gap:
            ran.append(run_job(job))
    return ran
