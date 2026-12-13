"""Atheris harness for the ledger's untrusted-input parsers.

Run from the repository root:

    pip install atheris
    DJANGO_SETTINGS_MODULE=config.settings python fuzz/fuzz_ledger.py -max_total_time=60

Any exception other than a clean ValueError is a finding.
"""

import os
import sys

import atheris

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
os.environ.setdefault("SECRET", "fuzzing-only")

import django  # noqa: E402

django.setup()

# Only code imported inside this block reports coverage back to the fuzzer.
with atheris.instrument_imports(include=["ledger", "catalog"]):
    from ledger import fuzz_target


def test_one_input(data: bytes) -> None:
    """Run one fuzz input."""
    fuzz_target.run(data)


if __name__ == "__main__":
    atheris.Setup(sys.argv, test_one_input)
    atheris.Fuzz()
