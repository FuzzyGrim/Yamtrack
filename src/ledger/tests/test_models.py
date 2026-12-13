from decimal import Decimal

from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.test import TestCase

from catalog.models import Kind, Work
from ledger.models import Experience, Opinion


class LedgerTests(TestCase):
    """Ledger invariants."""

    def setUp(self):
        """Create a user and a work."""
        self.user = get_user_model().objects.create_user("u", password="p")  # noqa: S106
        self.work = Work.objects.create(kind=Kind.MOVIE, title="A")

    def test_experience_needs_exactly_one_subject(self):
        """An Experience with no subject, or two, is rejected."""
        with self.assertRaises(IntegrityError), transaction.atomic():
            Experience.objects.create(user=self.user)
        other = Work.objects.create(kind=Kind.MOVIE, title="B")
        from catalog.models import Part  # noqa: PLC0415

        part = Part.objects.create(work=other, number=1)
        with self.assertRaises(IntegrityError), transaction.atomic():
            Experience.objects.create(user=self.user, work=self.work, part=part)

    def test_experience_idempotent_by_source_ref(self):
        """The same import row cannot be stored twice."""
        Experience.objects.create(
            user=self.user, work=self.work, source="trakt", source_ref="9"
        )
        with self.assertRaises(IntegrityError), transaction.atomic():
            Experience.objects.create(
                user=self.user, work=self.work, source="trakt", source_ref="9"
            )
        Experience.objects.create(user=self.user, work=self.work)
        Experience.objects.create(user=self.user, work=self.work)

    def test_one_standing_opinion_many_entry_opinions(self):
        """One standing opinion per subject; any number per experience."""
        Opinion.objects.create(user=self.user, work=self.work, rating=Decimal("4.5"))
        with self.assertRaises(IntegrityError), transaction.atomic():
            Opinion.objects.create(user=self.user, work=self.work)
        exp = Experience.objects.create(user=self.user, work=self.work)
        Opinion.objects.create(user=self.user, work=self.work, experience=exp)
        Opinion.objects.create(user=self.user, work=self.work, experience=exp)

    def test_rating_range(self):
        """Ratings outside 0.5 to 5 are rejected by the database."""
        with self.assertRaises(IntegrityError), transaction.atomic():
            Opinion.objects.create(user=self.user, work=self.work, rating=Decimal(0))
