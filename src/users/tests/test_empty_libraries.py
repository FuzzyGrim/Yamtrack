from django.contrib.auth import get_user_model
from django.test import TestCase

from ledger import navigation


class EmptyLibraryTests(TestCase):
    """Empty libraries leave the menus, and the choice is the user's."""

    def setUp(self):
        """One user who tracks nothing."""
        self.user = get_user_model().objects.create_user(username="empty")

    def keys(self):
        """Every key in the built sidebar."""
        groups = navigation.build(self.user, "/", self.user.get_enabled_media_types())
        return [node["key"] for node, _depth in navigation.flat(groups)]

    def test_modes_and_keep(self):
        """Visitors skip empty libraries by default; the owner's menu keeps them."""
        self.assertIn("visual/manhua", self.keys())
        self.assertFalse(navigation.offers_list(self.user, "movie"))
        self.user.nav_prefs = {"_empty": "hide"}
        self.assertNotIn("visual/manhua", self.keys())
        self.user.nav_prefs["visual/manhua"] = {"keep": True}
        self.assertIn("visual/manhua", self.keys())
        self.user.nav_prefs = {"_empty": "show"}
        self.assertTrue(navigation.offers_list(self.user, "movie"))
