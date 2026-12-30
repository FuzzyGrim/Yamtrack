from django.contrib.auth import get_user_model
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase

BEFORE = [("lists", "0005_customlistitem_unique_list_item_id")]
AFTER = [("lists", "0007_customlist_unique_owner_name")]


class UniqueListNameMigrationTests(TransactionTestCase):
    """Tests for the migrations that make the list names unique."""

    def test_duplicate_lists_are_renamed(self):
        """Only the newer lists with the same name and owner are renamed."""
        executor = MigrationExecutor(connection)
        self.addCleanup(self.migrate_to_latest)

        # Only the lists are rolled back, so the users are created as usual
        one = get_user_model().objects.create_user(username="one")
        two = get_user_model().objects.create_user(username="two")

        executor.migrate(BEFORE)
        old_apps = executor.loader.project_state(BEFORE).apps
        list_model = old_apps.get_model("lists", "CustomList")
        long_name = "a" * 255
        expected = [
            (one, "Watchlist", "Watchlist"),
            (one, "Watchlist", "Watchlist (3)"),
            (one, "Watchlist (2)", "Watchlist (2)"),
            (one, "Watchlist", "Watchlist (4)"),
            (two, "Watchlist", "Watchlist"),
            (one, long_name, long_name),
            (one, long_name, "a" * 251 + " (2)"),
        ]
        for owner, name, _ in expected:
            list_model.objects.create(owner_id=owner.id, name=name)

        executor = MigrationExecutor(connection)
        executor.migrate(AFTER)
        new_apps = executor.loader.project_state(AFTER).apps
        new_list_model = new_apps.get_model("lists", "CustomList")

        self.assertEqual(
            list(new_list_model.objects.order_by("id").values_list("name", flat=True)),
            [new_name for _, _, new_name in expected],
        )

    def migrate_to_latest(self):
        """Leave the database as the other tests expect it."""
        executor = MigrationExecutor(connection)
        executor.migrate(executor.loader.graph.leaf_nodes())
