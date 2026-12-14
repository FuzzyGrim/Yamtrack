import importlib
import tempfile

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings

from app.models import Item, MediaTypes, Movie, Sources, Status
from ledger import compare, tasks


class CompareTests(TestCase):
    """The nightly comparison flags rows the ledger copy is missing."""

    def setUp(self):
        """Create one Yamtrack movie."""
        self.user = get_user_model().objects.create_user("c", password="p")  # noqa: S106
        item = Item.objects.create(
            media_id="1",
            source=Sources.TMDB.value,
            media_type=MediaTypes.MOVIE.value,
            title="M",
            image="x",
        )
        Movie.objects.bulk_create(
            [Movie(user=self.user, item=item, status=Status.COMPLETED.value)]
        )

    def test_mismatch_then_clean_after_sync(self):
        """Before sync the ledger is short by one; after sync it matches."""
        before = compare.compare()
        self.assertEqual(len(before["mismatches"]), 1)
        backfill_run = tasks.sync_ledger()
        self.assertEqual(backfill_run["progress"], 1)
        after = compare.compare()
        self.assertEqual(after["mismatches"], [])
        self.assertEqual(after["yamtrack"], after["ledger"])

    def test_compare_job_returns_result(self):
        """The job wraps the comparison."""
        self.assertIn("mismatches", tasks.compare_ledger())

    def test_backup_job_needs_a_directory(self):
        """No directory configured means no backup and no error."""
        with override_settings(ML_BACKUP_DIR="", ML_BACKUP_POLICY=""):
            self.assertIsNone(tasks.run_backup())
        with (
            tempfile.TemporaryDirectory() as tmp,
            override_settings(ML_BACKUP_DIR=tmp, ML_BACKUP_POLICY=""),
        ):
            self.assertTrue(tasks.run_backup()[0].endswith(".zip"))

    def test_job_modules_import(self):
        """Every module the job runner imports at start exists."""
        for name in (
            "app.tasks",
            "events.tasks",
            "integrations.tasks",
            "ownership.tasks",
            "relations.tasks",
            "ledger.tasks",
        ):
            importlib.import_module(name)
