import tempfile
from decimal import Decimal
from pathlib import Path

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone

from catalog.models import Edition, ExternalId, Kind, Part, Work
from ledger import backup, markdown
from ledger.jsonl_export import export_jsonl
from ledger.jsonl_import import import_jsonl
from ledger.models import Experience, Opinion, Progress
from ownership.models import Entitlement, Possession
from relations.models import Franchise, FranchiseMembership, Relation


def snapshot(user):
    """Return a comparable picture of a user's personal data, ids removed."""
    lines = sorted(
        line for line in export_jsonl(user) if not line.startswith('{"type": "header"')
    )
    # ids differ between instances, so drop them from every line
    import json  # noqa: PLC0415

    cleaned = []
    for line in lines:
        rec = json.loads(line)
        for key in ("id", "work", "edition", "part", "from", "to", "experience"):
            rec.pop(key, None)
        cleaned.append(json.dumps(rec, sort_keys=True))
    return sorted(cleaned)


class PortabilityTests(TestCase):
    """Export then import reproduces the data (invariant 7)."""

    def setUp(self):
        """Build a small but complete library for user one."""
        User = get_user_model()  # noqa: N806
        self.one = User.objects.create_user("one", password="p")  # noqa: S106
        self.two = User.objects.create_user("two", password="p")  # noqa: S106
        self.show = Work.objects.create(kind=Kind.SHOW, title="Show", facets=["anime"])
        self.movie = Work.objects.create(kind=Kind.MOVIE, title="Movie")
        self.sequel = Work.objects.create(kind=Kind.MOVIE, title="Movie 2")
        ExternalId.objects.create(work=self.show, namespace="mal:anime", value="1")
        ExternalId.objects.create(work=self.movie, namespace="tmdb:movie", value="2")
        ExternalId.objects.create(work=self.sequel, namespace="tmdb:movie", value="3")
        ed = Edition.objects.create(work=self.show, number=1, title="S1")
        part = Part.objects.create(work=self.show, edition=ed, number=1, title="E1")
        exp = Experience.objects.create(
            user=self.one,
            part=part,
            ended_at=timezone.now(),
            source="yamtrack",
            source_ref="ep:1",
        )
        Experience.objects.create(user=self.one, work=self.movie, amount=120)
        Opinion.objects.create(
            user=self.one,
            work=self.movie,
            rating=Decimal("4.5"),
            review_md="Good *film*",
            tags=["x"],
        )
        Opinion.objects.create(user=self.one, part=part, experience=exp, review_md="ep")
        Progress.objects.create(
            user=self.one, work=self.show, status="In progress", amount=3
        )
        Possession.objects.create(
            user=self.one,
            work=self.movie,
            form="Blu-ray",
            price=Decimal("9.99"),
            currency="EUR",
        )
        Entitlement.objects.create(
            user=self.one,
            work=self.movie,
            store="steam",
            kind="purchase",
            source="steam",
            source_ref="9",
        )
        Relation.objects.create(
            from_work=self.movie, to_work=self.sequel, type="sequel"
        )
        fr = Franchise.objects.create(name="F", wikidata_qid="Q1")
        FranchiseMembership.objects.create(franchise=fr, work=self.movie)
        Experience.objects.create(user=self.two, work=self.movie)

    def test_round_trip_into_empty_instance(self):
        """Import into a user with an empty catalog reproduces every record."""
        lines = list(export_jsonl(self.one))
        before = snapshot(self.one)
        # empty the instance
        for model in (Experience, Opinion, Progress, Possession, Entitlement, Relation):
            model.objects.all().delete()
        FranchiseMembership.objects.all().delete()
        Franchise.objects.all().delete()
        Part.objects.all().delete()
        Edition.objects.all().delete()
        ExternalId.objects.all().delete()
        Work.objects.all().delete()
        counts = import_jsonl(self.one, lines)
        self.assertEqual(snapshot(self.one), before)
        self.assertGreater(counts["work"], 0)

    def test_import_is_idempotent(self):
        """Importing the same export twice creates nothing the second time."""
        lines = list(export_jsonl(self.one))
        import_jsonl(self.one, lines)
        again = import_jsonl(self.one, lines)
        self.assertEqual(again, {})

    def test_export_holds_only_that_users_personal_rows(self):
        """User two's experience is not in user one's export."""
        text = "\n".join(export_jsonl(self.one))
        self.assertNotIn("two", text)
        self.assertEqual(Experience.objects.filter(user=self.two).count(), 1)

    def test_unknown_schema_is_rejected(self):
        """An export from a newer schema is refused, not half-applied."""
        with self.assertRaises(ValueError):
            import_jsonl(self.one, ['{"type": "header", "schema": 99}'])

    def test_markdown_round_trip(self):
        """Rating, review, tags and spoiler survive Markdown export and import."""
        data = markdown.export_markdown(self.one)
        Opinion.objects.filter(user=self.one, work=self.movie).update(
            rating=None, review_md="", tags=[]
        )
        self.assertEqual(markdown.import_markdown(self.one, data), 1)
        op = Opinion.objects.get(user=self.one, work=self.movie, experience=None)
        self.assertEqual(op.rating, Decimal("4.5"))
        self.assertEqual(op.review_md, "Good *film*")
        self.assertEqual(op.tags, ["x"])

    def test_backup_and_restore(self):
        """A backup zip holds the export and a restore is repeat-safe."""
        with tempfile.TemporaryDirectory() as tmp:
            first = backup.make_backup(tmp, keep=2)
            self.assertTrue(first.exists())
            for _ in range(3):
                backup.make_backup(tmp, keep=2)
            self.assertLessEqual(len(list(Path(tmp).glob("medialedger-*.zip"))), 2)
            self.assertEqual(backup.restore_user_export(first, "one"), {})
