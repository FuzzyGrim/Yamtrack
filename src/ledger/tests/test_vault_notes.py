import io
import zipfile

from django.contrib.auth import get_user_model
from django.test import TestCase

from app.models import Item, Movie, Sources, Status
from catalog.backfill import work_for_item
from ledger import vault
from ledger.models import Progress


def rewrite(data, old, new):
    """Edit every file of a vault zip."""
    out = io.BytesIO()
    with (
        zipfile.ZipFile(io.BytesIO(data)) as source,
        zipfile.ZipFile(out, "w") as target,
    ):
        for name in source.namelist():
            target.writestr(name, source.read(name).decode().replace(old, new))
    return out.getvalue()


class VaultNotesTests(TestCase):
    """Entry notes go out to the vault and come back."""

    def test_round_trip_and_conflict(self):
        """Round trip and conflict."""
        user = get_user_model().objects.create_user(
            username="u",
            password="p",  # noqa: S106
        )
        item = Item.objects.create(
            media_id="1",
            source=Sources.MANUAL.value,
            media_type="movie",
            title="Film",
            image="http://example.com/i.jpg",
        )
        movie = Movie.objects.create(
            user=user, item=item, status=Status.PLANNING.value, notes="first"
        )
        work = work_for_item(item)
        Progress.objects.get_or_create(
            user=user, work=work, defaults={"status": "Planning"}
        )
        data = vault.export_vault(user)

        result = vault.import_vault(user, rewrite(data, "first", "from obsidian"))

        movie.refresh_from_db()
        self.assertEqual(movie.notes, "from obsidian")
        self.assertEqual(result["notes"], 1)
        result = vault.import_vault(user, rewrite(data, "first", "stale edit"))
        self.assertEqual(len(result["conflicts"]), 1)
        movie.refresh_from_db()
        self.assertEqual(movie.notes, "from obsidian")
