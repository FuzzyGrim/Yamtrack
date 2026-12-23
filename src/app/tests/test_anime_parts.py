"""Anime parts: Steins;Gate and its films and specials become one entry."""

from django.test import SimpleTestCase

from app import anime_parts

GRAPH = {
    "1": ("Steins;Gate", "2011-04", "tv", [("2", "side_story"), ("3", "sequel")]),
    "2": ("Poriomania", "2011-12", "special", [("1", "parent_story")]),
    "3": ("Fuka Ryouiki", "2013-04", "movie", [("1", "prequel"), ("4", "sequel")]),
    "4": ("Steins;Gate 0", "2018-04", "tv", [("3", "prequel")]),
    "9": ("Other show", "2020-01", "tv", []),
}


def fetch(mal_id):
    """Return a fake MAL node."""
    title, start, kind, edges = GRAPH[mal_id]
    return {"id": mal_id, "title": title, "start": start, "kind": kind, "edges": edges}


class AnimePartsTests(SimpleTestCase):
    """The plan puts every part under the first show."""

    def test_steins_gate(self):
        """Film is a movie, OVA a special, the later TV entry the second season."""
        plan = anime_parts.plan({"1", "2", "3", "4", "9"}, fetch)
        self.assertEqual(list(plan), ["1"])
        self.assertEqual(
            sorted(plan["1"]),
            [("2", "special", 1), ("3", "movie", 1), ("4", "season", 2)],
        )

    def test_two_films_stay_separate(self):
        """Films with no show between them are two works, not parent and child."""
        graph = {
            "7": ("Vampire Hunter D", "1985", "movie", [("8", "sequel")]),
            "8": ("Vampire Hunter D (2000)", "2001", "movie", [("7", "prequel")]),
        }

        def film(mal_id):
            title, start, kind, edges = graph[mal_id]
            return {
                "id": mal_id,
                "title": title,
                "start": start,
                "kind": kind,
                "edges": edges,
            }

        self.assertEqual(anime_parts.plan({"7", "8"}, film), {})

    def test_root_is_the_first_show_even_if_a_film_is_tracked_first(self):
        """A tracked sequel group without the first show roots at the earliest show."""
        plan = anime_parts.plan({"3", "4"}, fetch)
        self.assertEqual(list(plan), ["4"])
        self.assertEqual(plan["4"], [("3", "movie", 1)])
