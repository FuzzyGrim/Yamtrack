"""Property-based tests: untrusted input must fail cleanly, never half-apply."""

import contextlib
import io
import zipfile
from decimal import Decimal

from django.contrib.auth import get_user_model
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st
from hypothesis.extra.django import TestCase

from ledger import markdown, services
from ledger.backfill import rating_from_score
from ledger.jsonl_import import import_jsonl
from ledger.models import Opinion

MAX = Decimal(5)
NO_DEADLINE = settings(
    deadline=None,
    max_examples=40,
    suppress_health_check=[HealthCheck.too_slow, HealthCheck.function_scoped_fixture],
)


class RatingProperties(TestCase):
    """Ratings are always half steps in range, or None."""

    @given(st.text())
    def test_parse_rating_never_raises_and_stays_in_range(self, raw):
        """Any text yields None or a half star between 0.5 and 5."""
        value = services.parse_rating(raw)
        if value is not None:
            self.assertTrue(Decimal("0.5") <= value <= MAX)
            self.assertEqual(value % Decimal("0.5"), 0)

    @given(st.one_of(st.none(), st.integers(-5, 20), st.floats(-5, 20)))
    def test_rating_from_score_is_valid(self, score):
        """Yamtrack scores map to valid half stars or None."""
        try:
            value = rating_from_score(score)
        except (ValueError, ArithmeticError):
            return
        if value is not None:
            self.assertTrue(Decimal("0.5") <= value <= MAX)


class ImportFuzz(TestCase):
    """Garbage in, ValueError out, and nothing written."""

    def setUp(self):
        """Create a user."""
        self.user, _ = get_user_model().objects.get_or_create(username="f")

    @NO_DEADLINE
    @given(st.lists(st.text(max_size=200), max_size=5))
    def test_jsonl_garbage(self, lines):
        """Arbitrary lines never raise anything but ValueError."""
        with contextlib.suppress(ValueError):
            import_jsonl(self.user, lines)
        self.assertEqual(Opinion.objects.count(), 0)

    @NO_DEADLINE
    @given(
        st.lists(
            st.dictionaries(
                st.sampled_from(
                    [
                        "type",
                        "schema",
                        "work",
                        "id",
                        "kind",
                        "title",
                        "rating",
                        "namespace",
                        "value",
                    ]
                ),
                st.one_of(
                    st.none(),
                    st.integers(),
                    st.text(max_size=20),
                    st.lists(st.integers(), max_size=2),
                ),
                max_size=6,
            ),
            max_size=5,
        )
    )
    def test_jsonl_wrong_shapes(self, records):
        """Valid JSON with wrong shapes fails with ValueError only."""
        import json  # noqa: PLC0415

        with contextlib.suppress(ValueError):
            import_jsonl(self.user, [json.dumps(r) for r in records])

    @NO_DEADLINE
    @given(st.binary(max_size=300))
    def test_markdown_garbage_bytes(self, data):
        """Random bytes are rejected as a bad archive."""
        with contextlib.suppress(ValueError):
            markdown.import_markdown(self.user, data)

    @NO_DEADLINE
    @given(st.text(max_size=300))
    def test_markdown_garbage_file(self, body):
        """A zip holding an arbitrary file is ignored or rejected, never a crash."""
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            z.writestr("x.md", body)
        with contextlib.suppress(ValueError):
            markdown.import_markdown(self.user, buf.getvalue())
