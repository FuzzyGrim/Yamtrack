from django.test import SimpleTestCase

from integrations.webhooks import anime_mappings

MAPPING = {
    "tvdb_show:1:s2": {"mal:61967": {"1-11": "1-11"}},
    "tvdb_show:2:s1": {"mal:1": {"1-12": "1-12"}, "mal:2": {"13-24": "1-12"}},
}


class AheadOfTheMappingTests(SimpleTestCase):
    """An airing episode just past the listed range keeps the same entry."""

    def find(self, show, season, episode):
        """Find."""
        return anime_mappings.get_mal_id_from_tvdb(MAPPING, show, season, episode)

    def test_next_episodes_continue(self):
        """Next episodes continue."""
        self.assertEqual(self.find(1, 2, 12), (61967, 12))
        self.assertEqual(self.find(1, 2, 13), (61967, 13))

    def test_far_past_the_end_is_not_guessed(self):
        """Far past the end is not guessed."""
        self.assertEqual(self.find(1, 2, 20), (None, None))

    def test_a_split_season_is_left_alone(self):
        """A split season is left alone."""
        self.assertEqual(self.find(2, 1, 25), (None, None))
