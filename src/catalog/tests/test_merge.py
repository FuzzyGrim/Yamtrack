from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase

from catalog import merge
from catalog.models import ExternalId, Kind, Work
from catalog.normalize import normalize_title
from ledger.models import Experience, Opinion, Progress
from ownership.models import Entitlement
from relations.models import Relation


class NormalizeTests(TestCase):
    """Titles compare equal across stores."""

    def test_variants_match(self):
        """Case, accents, marks and edition words are ignored."""
        pairs = [
            ("Hades\N{TRADE MARK SIGN}", "hades"),
            ("Pok\N{LATIN SMALL LETTER E WITH ACUTE}mon", "Pokemon"),
            ("Witcher 3: Game of the Year Edition", "witcher 3"),
            ("Tom & Jerry", "tom and jerry"),
        ]
        for a, b in pairs:
            self.assertEqual(normalize_title(a), normalize_title(b))
        self.assertNotEqual(normalize_title("Alien"), normalize_title("Aliens"))


class MergeTests(TestCase):
    """Merging moves everything and resolves clashes."""

    def setUp(self):
        """Two copies of one game plus a third work."""
        self.user = get_user_model().objects.create_user("m", password="p")  # noqa: S106
        self.a = Work.objects.create(kind=Kind.GAME, title="Hades")
        self.b = Work.objects.create(kind=Kind.GAME, title="HADES")
        self.c = Work.objects.create(kind=Kind.GAME, title="Other")
        ExternalId.objects.create(work=self.a, namespace="igdb:game", value="1")
        ExternalId.objects.create(work=self.b, namespace="steam:game", value="2")

    def test_find_duplicates(self):
        """Only same-kind same-title works are grouped."""
        groups = merge.find_duplicates()
        self.assertEqual([[w.id for w in g] for g in groups], [[self.a.id, self.b.id]])

    def test_sequel_marks_keep_titles_apart(self):
        """Titles that differ by exclamation or question marks are not duplicates."""
        Work.objects.create(kind=Kind.SHOW, title="Maou-sama!")
        Work.objects.create(kind=Kind.SHOW, title="Maou-sama!!")
        self.assertEqual(len(merge.find_duplicates()), 1)  # still only Hades/HADES

    def test_merge_moves_data_and_resolves_conflicts(self):
        """Rows move; clashing progress and standing opinions keep the target's."""
        Experience.objects.create(user=self.user, work=self.b)
        Progress.objects.create(user=self.user, work=self.a, status="Completed")
        Progress.objects.create(user=self.user, work=self.b, status="Planning")
        Opinion.objects.create(user=self.user, work=self.a, rating=Decimal(4))
        Opinion.objects.create(user=self.user, work=self.b, rating=Decimal(2))
        Entitlement.objects.create(
            user=self.user,
            work=self.b,
            store="steam",
            kind="purchase",
            source="s",
            source_ref="2",
        )
        Relation.objects.create(from_work=self.b, to_work=self.c, type="sequel")
        Relation.objects.create(from_work=self.a, to_work=self.b, type="similar")
        merge.merge(self.a, self.b)
        self.assertFalse(Work.objects.filter(pk=self.b.pk).exists())
        self.assertEqual(Experience.objects.get().work, self.a)
        self.assertEqual(Progress.objects.get().status, "Completed")
        self.assertEqual(Opinion.objects.get().rating, Decimal(4))
        self.assertEqual(Entitlement.objects.get().work, self.a)
        ids = {e.namespace for e in self.a.external_ids.all()}
        self.assertEqual(ids, {"igdb:game", "steam:game"})
        self.assertEqual(Relation.objects.get().to_work, self.c)  # self-edge removed

    def test_cannot_merge_into_self(self):
        """A work cannot be merged into itself."""
        with self.assertRaises(ValueError):
            merge.merge(self.a, self.a)
