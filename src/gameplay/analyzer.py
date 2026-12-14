"""save-file-analyzer adapter: store its summary JSON as a Run."""

import json
import shutil
import subprocess
from decimal import Decimal

from django.conf import settings

from gameplay.models import Run


def analyzer_summary(user, work, summary, label="", source_ref=""):
    """Store a save-file-analyzer summary JSON as a Run. Repeats update in place."""
    if not isinstance(summary, dict):
        msg = "Expected a JSON object"
        raise ValueError(msg)  # noqa: TRY004
    ref = source_ref or str(summary.get("save") or summary.get("file") or label)
    hours = summary.get("hours") or summary.get("play_time_hours")
    run, _ = Run.objects.update_or_create(
        user=user,
        source="save-analyzer",
        source_ref=ref[:200],
        defaults={
            "work": work,
            "label": label or ref[:120],
            "hours": Decimal(str(hours)) if isinstance(hours, int | float) else None,
            "summary": summary,
        },
    )
    return run


def run_analyzer(user, work, save_path):
    """Run the configured analyzer command on one save file and store its JSON.

    ML_SAVE_ANALYZER_CMD is the command (for example 'sl2-analyzer --json');
    the save path is appended. No shell is involved.
    """
    command = (getattr(settings, "ML_SAVE_ANALYZER_CMD", "") or "").split()
    if not command or shutil.which(command[0]) is None:
        msg = "ML_SAVE_ANALYZER_CMD is not set or not installed"
        raise ValueError(msg)
    done = subprocess.run(  # noqa: S603
        [*command, str(save_path)],
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    if done.returncode != 0:
        msg = f"Analyzer failed: {done.stderr[-300:]}"
        raise ValueError(msg)
    return analyzer_summary(user, work, json.loads(done.stdout), label=str(save_path))
