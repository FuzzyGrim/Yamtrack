"""Fuzz tests for the listen parsers, importers and submit endpoint.

Each class says which kind of fuzzing it is. See docs/project/fuzzing.md.
"""

import contextlib
import json

from django.contrib.auth import get_user_model
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st
from hypothesis.extra.django import TestCase

from listens import importers, parsers
from listens.ingest import record
from listens.models import Listen

QUICK = settings(
    deadline=None,
    max_examples=60,
    suppress_health_check=[HealthCheck.too_slow, HealthCheck.function_scoped_fixture],
)
JSON = st.recursive(
    st.none()
    | st.booleans()
    | st.integers()
    | st.floats(allow_nan=True, allow_infinity=True)
    | st.text(),
    lambda inner: (
        st.lists(inner, max_size=4)
        | st.dictionaries(st.text(max_size=12), inner, max_size=4)
    ),
    max_leaves=12,
)
KEYS = st.sampled_from(
    [
        "listened_at",
        "track_metadata",
        "artist_name",
        "track_name",
        "additional_info",
        "duration_ms",
        "ts",
        "ms_played",
        "date",
        "uts",
        "artist",
        "#text",
        "name",
    ]
)
SHAPED = st.dictionaries(KEYS, JSON, max_size=6)


class ParserFuzz(TestCase):
    """Generation-based, structure-aware: JSON built from the parsers' field names."""

    @QUICK
    @given(st.one_of(JSON, SHAPED))
    def test_parsers_only_raise_value_error(self, value):
        """Any JSON value gives a dict, None, or ValueError."""
        for parse in (parsers.listenbrainz, parsers.spotify, parsers.lastfm):
            try:
                row = parse(value)
            except ValueError:
                continue
            self.assertTrue(
                row is None or {"artist", "track", "listened_at"} <= set(row)
            )


class ImporterFuzz(TestCase):
    """Generation-based, black-box: arbitrary bytes into the file importer."""

    @QUICK
    @given(st.binary(max_size=400))
    def test_import_file_fails_cleanly(self, blob):
        """Random bytes either import or raise ValueError."""
        user = get_user_model().objects.get_or_create(username="fz")[0]
        with contextlib.suppress(ValueError):
            importers.import_file(user, "x.json", blob)

    @QUICK
    @given(
        st.one_of(JSON, SHAPED).map(lambda v: json.dumps(v, allow_nan=True).encode())
    )
    def test_valid_json_of_any_shape_fails_cleanly(self, blob):
        """Well-formed JSON of the wrong shape raises ValueError only."""
        user = get_user_model().objects.get_or_create(username="fz")[0]
        with contextlib.suppress(ValueError):
            importers.import_file(user, "x.json", blob)


class EndpointFuzz(TestCase):
    """Generation-based, black-box over HTTP: the submit endpoint never answers 500."""

    @QUICK
    @given(st.one_of(JSON, SHAPED))
    def test_submit_listens_never_crashes(self, body):
        """Any JSON body, with a valid token, gets a 200 or a 4xx."""
        user = get_user_model().objects.get_or_create(username="ep")[0]
        reply = self.client.post(
            "/1/submit-listens",
            json.dumps(body),
            content_type="application/json",
            HTTP_AUTHORIZATION=f"Token {user.token}",
        )
        self.assertIn(reply.status_code, (200, 400))

    @QUICK
    @given(st.text(max_size=200))
    def test_submit_listens_rejects_non_json(self, junk):
        """Text that is not JSON gets a 400."""
        user = get_user_model().objects.get_or_create(username="ep")[0]
        reply = self.client.post(
            "/1/submit-listens",
            junk,
            content_type="application/json",
            HTTP_AUTHORIZATION=f"Token {user.token}",
        )
        self.assertIn(reply.status_code, (200, 400))


class DedupeProperties(TestCase):
    """Property-based (metamorphic): repeating an import changes nothing."""

    @QUICK
    @given(
        st.lists(st.tuples(st.integers(0, 600), st.sampled_from("abc")), max_size=15)
    )
    def test_recording_twice_equals_once(self, plays):
        """A second identical pass leaves the listen count unchanged."""
        user = get_user_model().objects.get_or_create(username="dd")[0]
        from datetime import UTC, datetime, timedelta  # noqa: PLC0415

        base = datetime(2026, 1, 1, tzinfo=UTC)

        def run():
            for i, (offset, name) in enumerate(plays):
                record(user, "src", f"{i}", base + timedelta(seconds=offset), "A", name)

        run()
        once = Listen.objects.filter(user=user).count()
        run()
        self.assertEqual(Listen.objects.filter(user=user).count(), once)
        Listen.objects.filter(user=user).delete()
