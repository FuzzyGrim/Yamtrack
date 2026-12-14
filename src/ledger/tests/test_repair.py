"""The repair command removes store-import rows from the game list."""

from io import StringIO

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase

from app.mixins import disable_fetch_releases
from app.models import Game, Item, Movie
from catalog.models import Kind, Work
from ownership.models import Entitlement


def _game(user, n, status, progress=0, *, owned=False):
    item = Item.objects.create(
        media_id=str(n), source="manual", media_type="game", title=f"G{n}", image="x"
    )
    work = Work.objects.create(kind=Kind.GAME, title=f"G{n}", item=item)
    if owned:
        Entitlement.objects.create(
            user=user, work=work, source="t", source_ref=str(n), store="steam"
        )
    Game.objects.bulk_create(
        [Game(item=item, user=user, status=status, progress=progress)]
    )
    return item


class RepairLibrary(TestCase):
    """Dry run changes nothing; --apply repairs; running twice is safe."""

    def setUp(self):
        """Rows as the old imports left them."""
        self.user = get_user_model().objects.create_user("u", password="p")  # noqa: S106
        self.owned = _game(self.user, 1, "Owned")
        self.planned_unplayed = _game(self.user, 2, "Planning", owned=True)
        self.planned_real = _game(self.user, 3, "Planning")  # no entitlement
        self.played = _game(self.user, 4, "Paused", progress=300, owned=True)
        self.endless = _game(self.user, 5, "Endless")
        with disable_fetch_releases():
            Game.objects.filter(item=self.endless).update(
                end_date="2024-01-01T00:00:00Z"
            )
            movie_item = Item.objects.create(
                media_id="9", source="manual", media_type="movie", title="M", image="x"
            )
            Movie.objects.bulk_create(
                [
                    Movie(
                        item=movie_item,
                        user=self.user,
                        status="Planning",
                        end_date="2024-01-01T00:00:00Z",
                    )
                ]
            )

    def _run(self, *args):
        out = StringIO()
        call_command("repair_library", *args, stdout=out)
        return out.getvalue()

    def test_dry_run_changes_nothing(self):
        """Without --apply the counts are printed and no row changes."""
        text = self._run()
        self.assertIn("dry run", text)
        self.assertEqual(Game.objects.count(), 5)

    def test_apply_removes_only_import_rows(self):
        """Owned and unplayed-owned Planning go; real choices stay."""
        self._run("--apply")
        titles = set(Game.objects.values_list("item__title", flat=True))
        self.assertEqual(titles, {"G3", "G4", "G5"})

    def test_apply_keeps_the_library_rows(self):
        """Ownership is untouched by the repair."""
        self._run("--apply")
        self.assertEqual(Entitlement.objects.count(), 2)

    def test_apply_clears_stale_end_dates(self):
        """Endless and Planning rows lose an end date they cannot have."""
        self._run("--apply")
        self.assertIsNone(Game.objects.get(item=self.endless).end_date)
        self.assertIsNone(Movie.objects.get().end_date)

    def test_second_run_is_a_no_op(self):
        """Idempotent."""
        self._run("--apply")
        text = self._run("--apply")
        self.assertIn("only ownership: 0", text)
