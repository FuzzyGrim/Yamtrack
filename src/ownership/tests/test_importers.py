import json
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase

from app.models import Game, Item
from catalog.models import Kind, Work
from ledger.models import Progress
from ownership import importers
from ownership.models import Entitlement

LEGENDARY = json.dumps(
    [
        {
            "app_name": "Sugar",
            "app_title": "Hades\N{TRADE MARK SIGN}",
            "metadata": {},
            "dlcs": [],
        },
        {
            "app_name": "Dlc1",
            "app_title": "Hades Soundtrack",
            "metadata": {"mainGameItem": {"id": "x"}},
        },
        {"app_name": "Fortnite", "app_title": "Outer Wilds", "metadata": {}},
    ]
)


class ImporterTests(TestCase):
    """Store imports record ownership, match existing games and repeat safely."""

    def setUp(self):
        """Create a user and one game already in the catalog."""
        self.user = get_user_model().objects.create_user("o", password="p")  # noqa: S106
        self.hades = Work.objects.create(kind=Kind.GAME, title="Hades")

    def test_legendary_matches_by_title_and_skips_dlc(self):
        """The trademark sign is ignored, DLC is skipped, a new game is created."""
        rows = importers.parse_legendary(LEGENDARY)
        self.assertEqual([r["store_id"] for r in rows], ["Sugar", "Fortnite"])
        counts = importers.apply(self.user, rows, "import:legendary")
        self.assertEqual(
            counts, {"rows": 2, "new_entitlements": 2, "new_works": 1, "new_listed": 2}
        )
        self.assertEqual(Entitlement.objects.get(work=self.hades).store, "epic")
        self.assertEqual(Work.objects.filter(kind=Kind.GAME).count(), 2)

    def test_repeat_is_idempotent(self):
        """A second import adds nothing."""
        rows = importers.parse_legendary(LEGENDARY)
        importers.apply(self.user, rows, "import:legendary")
        again = importers.apply(self.user, rows, "import:legendary")
        self.assertEqual(again["new_entitlements"], 0)
        self.assertEqual(again["new_works"], 0)
        self.assertEqual(Entitlement.objects.count(), 2)

    def test_csv_fields_and_errors(self):
        """CSV carries kind, price and date; a bad row changes nothing."""
        text = (
            "store,title,kind,price,currency,acquired_on\n"
            "gog,Hades,purchase,9.99,eur,2024-05-01\n"
        )
        importers.apply(self.user, importers.parse_csv(text), "import:csv")
        ent = Entitlement.objects.get()
        self.assertEqual(
            (ent.price, ent.currency, str(ent.acquired_on)),
            (Decimal("9.99"), "EUR", "2024-05-01"),
        )
        bad = "store,title,kind\ngog,Fine,purchase\ngog,Broken,not-a-kind\n"
        with self.assertRaises(ValueError):
            importers.apply(self.user, importers.parse_csv(bad), "import:csv")
        self.assertEqual(Entitlement.objects.count(), 1)
        self.assertFalse(Work.objects.filter(title="Fine").exists())

    def test_never_touches_planning(self):
        """Nothing imported becomes Planning."""
        importers.apply(
            self.user, importers.parse_legendary(LEGENDARY), "import:legendary"
        )
        self.assertFalse(Progress.objects.filter(status="Planning").exists())

    def test_lands_on_game_list_as_backlog_never_planning(self):
        """Owned games get Backlog; wishlist rows get Wishlist and no ownership."""
        importers.apply(
            self.user, importers.parse_legendary(LEGENDARY), "import:legendary"
        )
        text = "store,title,status\nepic,Silksong,Wishlist\n"
        importers.apply(self.user, importers.parse_csv(text), "import:csv")
        statuses = {g.item.title: g.status for g in Game.objects.filter(user=self.user)}
        self.assertEqual(
            statuses,
            {"Hades": "Backlog", "Outer Wilds": "Backlog", "Silksong": "Wishlist"},
        )
        self.assertFalse(Entitlement.objects.filter(work__title="Silksong").exists())
        self.assertEqual(Game.objects.filter(status="Planning").count(), 0)

    def test_existing_list_entry_keeps_its_status(self):
        """A game already marked Completed stays Completed."""
        item = Item.objects.create(
            media_id="9", source="igdb", media_type="game", title="Hades", image="x"
        )
        self.hades.item = item
        self.hades.save()
        Game.objects.bulk_create([Game(item=item, user=self.user, status="Completed")])
        importers.apply(
            self.user, importers.parse_legendary(LEGENDARY), "import:legendary"
        )
        self.assertEqual(Game.objects.get(item=item).status, "Completed")

    def test_owned_not_planned_import_choice(self):
        """An import can put new games on the list as Owned, not planned."""
        rows = [{"store": "gog", "title": "Tormentum"}]
        importers.apply(self.user, rows, "t", "Owned")
        self.assertEqual(Game.objects.get(user=self.user).status, "Owned")
        with self.assertRaises(ValueError):
            importers.apply(self.user, rows, "t", "Planning")
