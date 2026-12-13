from django.test import SimpleTestCase

from ledger import fuzz_target

SEEDS = [
    b"",
    b"4.5",
    b"---\nids: x\n---\n\nbody",
    b'"2026-01-01"',
    b"[1,2]",
    b"{}",
    b"\xff\xfe",
    b'"1e999999"',
]


class FuzzTargetTests(SimpleTestCase):
    """The fuzz entry point accepts every seed without an unexpected error."""

    def test_seeds(self):
        """Seeds run clean."""
        for seed in SEEDS:
            fuzz_target.run(seed)
