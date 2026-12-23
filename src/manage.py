#!/usr/bin/env python
"""Django's command-line utility for administrative tasks."""

import os
import sys

import django
from django.core.management import execute_from_command_line

KEYED_COMMANDS = {
    "backfill_ledger",
    "backfill_music",
    "fetch_covers",
    "import_listens",
    "run_job",
    "shell",
}


def main():
    """Run administrative tasks."""
    if "test" in sys.argv:
        os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.test_settings")
    else:
        os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

    if len(sys.argv) > 1 and sys.argv[1] in KEYED_COMMANDS:
        # commands that call providers need the vault and panel keys too
        django.setup()
        from integrations import provider_keys  # noqa: PLC0415

        provider_keys.apply()

    execute_from_command_line(sys.argv)


if __name__ == "__main__":
    main()
