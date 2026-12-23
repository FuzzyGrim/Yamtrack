from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from catalog.models import Kind, Work
from gameplay.models import Run
from ledger.models import Fit
from ledger.services import log_experience
from ownership import spending
from ownership.models import Entitlement, Possession, Subscription


class SpendingTests(TestCase):
    """Subscriptions, leaving dates and cost per hour."""

    def setUp(self):
        """Log a user in."""
        self.user = get_user_model().objects.create_user("s", password="p")  # noqa: S106
        self.client.force_login(self.user)
        self.game = Work.objects.create(kind=Kind.GAME, title="Hades")

    def test_subscription_page(self):
        """A yearly price is spread over months; bad prices are refused."""
        url = reverse("ml_subscriptions")
        self.client.post(
            url,
            {
                "action": "add",
                "name": "Game Pass",
                "price": "120",
                "currency": "eur",
                "period": "year",
            },
        )
        self.client.post(url, {"action": "add", "name": "Bad", "price": "nan"})
        self.assertEqual(Subscription.objects.count(), 1)
        self.assertEqual(spending.monthly_totals(self.user), {"EUR": Decimal("10.00")})
        self.assertContains(self.client.get(url), "Game Pass")
        row = Subscription.objects.get()
        self.client.post(url, {"action": "remove", "id": row.id})
        self.assertFalse(Subscription.objects.exists())

    def test_leaving_dates(self):
        """Only subscription titles leaving soon are listed."""
        entry = Entitlement.objects.create(
            user=self.user, work=self.game, store="gamepass", kind="subscription"
        )
        soon = timezone.localdate() + timedelta(days=5)
        self.client.post(
            reverse("ml_subscriptions"),
            {"action": "leaves", "id": entry.id, "leaves_on": soon.isoformat()},
        )
        self.assertEqual([e.work for e in spending.leaving(self.user)], [self.game])

    def test_cost_per_hour(self):
        """Runs give hours for games; set length times logs for the rest."""
        Entitlement.objects.create(
            user=self.user,
            work=self.game,
            store="steam",
            kind="purchase",
            price=Decimal(20),
            currency="EUR",
        )
        Run.objects.create(user=self.user, work=self.game, hours=Decimal(10))
        film = Work.objects.create(kind=Kind.MOVIE, title="Heat")
        Possession.objects.create(
            user=self.user, work=film, form="disc", price=Decimal(9), currency="EUR"
        )
        Fit.objects.create(user=self.user, work=film, minutes=180)
        log_experience(self.user, film)
        rows = {r["work"].title: r["per_hour"] for r in spending.cost_rows(self.user)}
        self.assertEqual(rows, {"Hades": Decimal("2.00"), "Heat": Decimal("3.00")})
        self.assertContains(self.client.get(reverse("ml_costs")), "Hades")
