from django.db import IntegrityError, transaction
from django.test import TestCase

from catalog.models import Kind, Work
from relations.models import Relation


class RelationTests(TestCase):
    """Edge constraints."""

    def test_edge_unique_and_no_self_edge(self):
        """An edge exists once per type and never points at itself."""
        a = Work.objects.create(kind=Kind.MOVIE, title="A")
        b = Work.objects.create(kind=Kind.MOVIE, title="B")
        Relation.objects.create(from_work=a, to_work=b, type="sequel")
        with self.assertRaises(IntegrityError), transaction.atomic():
            Relation.objects.create(from_work=a, to_work=b, type="sequel")
        with self.assertRaises(IntegrityError), transaction.atomic():
            Relation.objects.create(from_work=a, to_work=a, type="adaptation")
