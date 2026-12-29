from django.contrib import admin
from django.contrib.admin.utils import lookup_field
from django.contrib.auth import get_user_model
from django.db import connection
from django.test import RequestFactory, TestCase
from django.test.utils import CaptureQueriesContext

from app.models import Item, MediaTypes, Sources
from lists.models import CustomList, CustomListItem


class ListsAdminQueriesTest(TestCase):
    """Test case for the number of queries on the lists admin changelists."""

    def setUp(self):
        """Create an admin user and a first list with one item."""
        self.credentials = {"username": "admin", "password": "12345"}
        self.admin = get_user_model().objects.create_superuser(**self.credentials)
        self.client.force_login(self.admin)
        self.add_list(0)

    def add_list(self, index):
        """Create a list with an item and return the list."""
        custom_list = CustomList.objects.create(
            name=f"List {index}",
            owner=self.admin,
        )
        item = Item.objects.create(
            title=f"Item {index}",
            media_id=str(index),
            media_type=MediaTypes.MOVIE.value,
            source=Sources.TMDB.value,
        )
        CustomListItem.objects.create(custom_list=custom_list, item=item)
        return custom_list

    def render_columns(self, model, params=None):
        """Return the column values of the changelist rows and the query count."""
        model_admin = admin.site._registry[model]
        request = RequestFactory().get("/", params or {})
        request.user = self.admin
        with CaptureQueriesContext(connection) as queries:
            changelist = model_admin.get_changelist_instance(request)
            rows = [
                [
                    lookup_field(name, obj, model_admin)[2]
                    for name in changelist.list_display[1:]
                ]
                for obj in changelist.result_list
            ]
        return rows, len(queries)

    def count_changelist_queries(self, model):
        """Return the number of queries to build the rows of a changelist."""
        return self.render_columns(model)[1]

    def test_customlist_changelist_queries_do_not_grow_with_rows(self):
        """Test that the list changelist does not query per list."""
        before = self.count_changelist_queries(CustomList)
        for index in range(1, 6):
            self.add_list(index)

        self.assertEqual(self.count_changelist_queries(CustomList), before)

    def test_customlist_changelist_columns(self):
        """Test the item count and last update columns of the list changelist."""
        CustomList.objects.create(name="Empty", owner=self.admin)
        last_added = CustomListItem.objects.get().date_added

        rows, _ = self.render_columns(CustomList)

        self.assertEqual(
            {row[0]: row[2:] for row in rows},
            {"Empty": [0, "-"], "List 0": [1, last_added]},
        )

    def test_customlist_changelist_sorts_by_stats_columns(self):
        """Test that the item count and last update columns are sortable."""
        bigger = self.add_list(1)
        for index in range(2, 4):
            item = Item.objects.create(
                title=f"Item {index}",
                media_id=str(index),
                media_type=MediaTypes.MOVIE.value,
                source=Sources.TMDB.value,
            )
            CustomListItem.objects.create(custom_list=bigger, item=item)

        # o=-2 and o=-3 sort by the third and fourth list_display columns.
        by_count, _ = self.render_columns(CustomList, {"o": "-2"})
        by_update, _ = self.render_columns(CustomList, {"o": "-3"})

        self.assertEqual([row[0] for row in by_count], ["List 1", "List 0"])
        self.assertEqual([row[0] for row in by_update], ["List 1", "List 0"])

    def test_customlistitem_changelist_queries_do_not_grow_with_rows(self):
        """Test that the list item changelist does not query per item."""
        before = self.count_changelist_queries(CustomListItem)
        for index in range(1, 6):
            self.add_list(index)

        self.assertEqual(self.count_changelist_queries(CustomListItem), before)
