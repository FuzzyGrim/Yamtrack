"""Atheris harness for the listen parsers (coverage-guided, gray-box).

Run from the repository root:

    pip install atheris
    DJANGO_SETTINGS_MODULE=config.settings python fuzz/fuzz_listens.py -max_total_time=60

The first byte picks the style: even runs mutated raw bytes (mutation-based),
odd builds a structured record (generation-based). Both are guided by coverage.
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
with atheris.instrument_imports(include=["listens", "catalog"]):
    from listens import fuzz_target


def test_one_input(data: bytes) -> None:
    """Run one fuzz input in the style its first byte selects."""
    if data and data[0] % 2:
        fuzz_target.run_structured(data[1:])
    else:
        fuzz_target.run(data[1:])


if __name__ == "__main__":
    atheris.Setup(sys.argv, test_one_input)
    atheris.Fuzz()
