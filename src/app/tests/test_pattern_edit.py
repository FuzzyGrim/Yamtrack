"""P1: saving an existing entry is never refused and changes nothing unasked."""

from datetime import UTC, datetime

from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.messages import get_messages
from django.forms.models import model_to_dict
from django.test import TestCase
from django.urls import reverse

from app import config
from app.models import NO_END_STATUSES, Status, TitleNote
from app.tests.pattern_fixtures import (
    TYPES,
    Forms,
    entry,
    model,
    offline,
    rolled_back,
)

DAY = datetime(2024, 3, 5, 12, 30, tzinfo=UTC)
LATER = datetime(2024, 4, 6, 18, 0, tzinfo=UTC)
JULY = datetime(2023, 7, 1, 12, 0, tzinfo=UTC)
DATES = {
    "none": {},
    "start": {"start_date": DAY},
    "end": {"end_date": LATER},
    "both": {"start_date": DAY, "end_date": LATER},
    "about": {"end_date": JULY, "date_precision": "year"},
    "about start": {"start_date": JULY, "start_precision": "year"},
    "unknown": {"date_precision": "unknown", "start_precision": "unknown"},
}
# TV and seasons take progress and dates from their episodes
COMPUTED = ("tv", "season")


class EditFormTests(TestCase):
    """Every type, every status, every shape of dates."""

    def setUp(self):
        """One user, no network."""
        self.user = get_user_model().objects.create_user(username="u")
        self.client.force_login(self.user)
        offline(self)

    def states(self, kind, status):
        """Yield the shapes of dates an entry in this status can have."""
        if kind in COMPUTED:
            yield "none", {}
            return
        # nothing has finished in these, so the form drops whatever says when it did
        dropped = ("end_date", "date_precision") if status in NO_END_STATUSES else ()
        for name, dates in DATES.items():
            yield name, {k: v for k, v in dates.items() if k not in dropped}

    def make(self, kind, status, dates, score=7.3):
        """Track one entry with something in every field the form has."""
        fields = {"status": status, "score": score, "notes": "Kept\n\nas is"}
        if kind not in COMPUTED:
            fields |= {"progress": 1 if kind == "movie" else 3, **dates}
        return entry(self.user, kind, **fields)

    def snapshot(self, media):
        """Return everything the edit screen could change."""
        row = model(media.item.media_type).objects.get(pk=media.pk)
        data = {**model_to_dict(row), **model_to_dict(row.item)}
        data.pop("progressed_at", None)
        data["note"] = list(TitleNote.objects.values_list("pace", "warnings"))
        return {
            k: v.replace(microsecond=0) if isinstance(v, datetime) else v
            for k, v in data.items()
        }

    def submit(self, media, **changes):
        """Open the edit form and send it; return the error messages."""
        item = media.item
        args = [item.source, item.media_type, item.media_id]
        if item.season_number is not None:
            args.append(item.season_number)
        page = self.client.get(
            reverse("track_modal", args=args), {"instance_id": media.pk}
        )
        self.assertEqual(page.status_code, 200)
        form = next(
            f
            for f in Forms(page.content.decode()).forms
            if "media_save" in f["attrs"].get("hx-post", "")
        )
        response = self.client.post(reverse("media_save"), {**form["data"], **changes})
        self.assertLess(response.status_code, 400)
        return [
            str(m)
            for m in get_messages(response.wsgi_request)
            if m.level >= messages.ERROR
        ]

    def test_saving_unchanged_changes_nothing(self):
        """Open the form on an entry in any state and press Update."""
        for kind in [*TYPES, "season"]:
            for status in Status.values:
                for name, dates in self.states(kind, status):
                    with rolled_back(self, kind=kind, status=status, dates=name):
                        media = self.make(kind, status, dates)
                        before = self.snapshot(media)
                        self.assertEqual(self.submit(media), [])
                        self.assertEqual(self.snapshot(media), before)

    def test_every_rating_scale_keeps_the_score(self):
        """A score shown on another scale is not rounded by saving."""
        for scale, _label in self.user._meta.get_field("rating_scale").choices:
            for score in (0, 0.1, 3.3, 7.3, 10):
                with rolled_back(self, scale=scale, score=score):
                    self.user.rating_scale = scale
                    self.user.save(update_fields=["rating_scale"])
                    media = self.make("movie", "Completed", {}, score=score)
                    before = self.snapshot(media)
                    self.assertEqual(self.submit(media), [])
                    self.assertEqual(self.snapshot(media), before)

    def test_every_status_can_follow_every_status(self):
        """Changing only the status is accepted, with whatever dates are there."""
        for kind in [*TYPES, "season"]:
            for old in Status.values:
                for new, _label in config.statuses_for(kind):
                    with rolled_back(self, kind=kind, old=old, new=new):
                        dates = DATES["start" if old in NO_END_STATUSES else "both"]
                        media = self.make(kind, old, {} if kind in COMPUTED else dates)
                        self.assertEqual(self.submit(media, status=new), [])
                        row = model(kind).objects.get(pk=media.pk)
                        self.assertEqual(row.status, new)

    def test_every_date_can_be_cleared(self):
        """Emptying a date field removes the date."""
        for kind in [k for k in TYPES if k not in COMPUTED]:
            for status in Status.values:
                for field in ("start_date", "end_date"):
                    if status in NO_END_STATUSES and field == "end_date":
                        continue
                    with rolled_back(self, kind=kind, status=status, field=field):
                        media = self.make(kind, status, DATES["both"])
                        if status in NO_END_STATUSES:
                            model(kind).objects.filter(pk=media.pk).update(
                                end_date=None
                            )
                        self.assertEqual(self.submit(media, **{field: ""}), [])
                        row = model(kind).objects.get(pk=media.pk)
                        self.assertIsNone(getattr(row, field))
