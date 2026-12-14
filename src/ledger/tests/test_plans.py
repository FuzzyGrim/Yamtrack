"""The ml plan, apply and undo flow."""

import json
from io import StringIO

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase

from catalog.models import Kind, Work
from ledger.models import Progress


def ml(*args):
    """Run the ml command and return its decoded envelope."""
    out = StringIO()
    call_command("ml", *args, stdout=out)
    return json.loads(out.getvalue())


class PlanTests(TestCase):
    """Preview writes nothing; apply and undo are exact and conflict-safe."""

    def setUp(self):
        """Two Planning games and a Planning film."""
        self.user = get_user_model().objects.create_user("p", password="p")  # noqa: S106
        for title, kind in (("A", Kind.GAME), ("B", Kind.GAME), ("C", Kind.MOVIE)):
            Progress.objects.create(
                user=self.user,
                work=Work.objects.create(kind=kind, title=title),
                status="Planning",
            )

    def test_edit_previews_then_apply_and_undo(self):
        """The plan changes nothing until applied, and undo restores it."""
        plan = ml(
            "edit",
            "--user",
            "p",
            "--select",
            "kind=game status=Planning",
            "--set",
            "status=Backlog",
        )["data"]
        self.assertEqual(len(plan["changes"]), 2)
        self.assertEqual(Progress.objects.filter(status="Backlog").count(), 0)
        ml("apply", str(plan["plan_id"]), "--user", "p")
        self.assertEqual(Progress.objects.filter(status="Backlog").count(), 2)
        ml("undo", str(plan["plan_id"]), "--user", "p")
        self.assertEqual(Progress.objects.filter(status="Planning").count(), 3)

    def test_drift_is_a_conflict(self):
        """A row changed after planning stops the whole apply."""
        plan = ml(
            "edit", "--user", "p", "--select", "kind=game", "--set", "status=Backlog"
        )["data"]
        Progress.objects.filter(work__title="A").update(status="Dropped")
        with self.assertRaises(CommandError) as ctx:
            ml("apply", str(plan["plan_id"]), "--user", "p")
        self.assertEqual(ctx.exception.returncode, 6)
        self.assertEqual(Progress.objects.filter(status="Backlog").count(), 0)

    def test_invalid_and_missing(self):
        """Bad input exits 10, unknown plan exits 3, describe works."""
        with self.assertRaises(CommandError) as ctx:
            ml("edit", "--user", "p", "--select", "kind=game", "--set", "status=Nope")
        self.assertEqual(ctx.exception.returncode, 10)
        with self.assertRaises(CommandError) as ctx:
            ml("apply", "999", "--user", "p")
        self.assertEqual(ctx.exception.returncode, 3)
        self.assertTrue(ml("describe")["ok"])
