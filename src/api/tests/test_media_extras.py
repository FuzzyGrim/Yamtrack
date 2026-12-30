from django.core.cache import cache

from app.models import MediaTypes

from .base import YamtrackApiTestCase


def build_anilist_page(characters, staff, *, has_next_page=False):
    """Build a fake AniList credits response page."""
    return {
        "data": {
            "Media": {
                "characters": {
                    "pageInfo": {"hasNextPage": has_next_page},
                    "edges": characters,
                },
                "staff": {
                    "pageInfo": {"hasNextPage": False},
                    "edges": staff,
                },
            },
        },
    }


def build_anilist_node(node_id, name):
    """Build a fake AniList character or staff node."""
    return {
        "id": node_id,
        "name": {"full": name},
        "image": {"large": f"https://s4.anilist.co/{node_id}.jpg"},
        "siteUrl": f"https://anilist.co/node/{node_id}",
    }


ANILIST_FIRST_PAGE = build_anilist_page(
    [
        {
            "role": "MAIN",
            "node": build_anilist_node(1, "Spike Spiegel"),
            "voiceActors": [build_anilist_node(95011, "Kouichi Yamadera")],
        },
        {
            "role": "SUPPORTING",
            "node": build_anilist_node(2, "Ein"),
            "voiceActors": [],
        },
    ],
    [
        {"role": "Director", "node": build_anilist_node(100, "Shinichirou Watanabe")},
        {"role": "Storyboard", "node": build_anilist_node(100, "Shinichirou Watanabe")},
        {"role": "Music", "node": build_anilist_node(101, "Yoko Kanno")},
    ],
    has_next_page=True,
)

ANILIST_SECOND_PAGE = build_anilist_page(
    [
        {
            "role": "MAIN",
            "node": build_anilist_node(3, "Faye Valentine"),
            "voiceActors": [build_anilist_node(95012, "Megumi Hayashibara")],
        },
    ],
    [],
)


class AnimeMangaExtrasTests(YamtrackApiTestCase):
    """Validate anime and manga cast, crew, creators, characters and images."""

    def setUp(self):
        """Clear cached provider data between tests."""
        super().setUp()
        cache.clear()

    def test_cast_invalid_language_returns_bad_request(self):
        """Cast should reject unknown languages and languages for non anime."""
        requests = [
            ((MediaTypes.ANIME.value, "mal", "1"), {"language": "klingon"}),
            ((MediaTypes.MOVIE.value, "tmdb", "603"), {"language": "english"}),
        ]

        for args, params in requests:
            response = self.call_api(
                "get",
                "api_media_cast",
                args=args,
                params=params,
                headers=self.auth_headers,
            )
            self.assertEqual(response.status_code, 400)


MANGAUPDATES_SERIES_RESPONSE = {
    "image": {
        "url": {
            "original": "https://cdn.mangaupdates.com/image/i1.jpg",
            "thumb": "https://cdn.mangaupdates.com/image/thumb/i1.jpg",
        },
        "width": 300,
        "height": 450,
    },
    "authors": [
        {"name": "MIURA Kentarou", "author_id": 10, "type": "Author"},
        {"name": "MIURA Kentarou", "author_id": 10, "type": "Artist"},
        {"name": "Studio Gaga", "author_id": None, "type": "Artist"},
    ],
}


class MangaUpdatesExtrasTests(YamtrackApiTestCase):
    """Validate MangaUpdates images and creators."""

    def setUp(self):
        """Clear cached provider data between tests."""
        super().setUp()
        cache.clear()


class BookExtrasTests(YamtrackApiTestCase):
    """Validate Open Library and Hardcover images and creators."""

    def setUp(self):
        """Clear cached provider data between tests."""
        super().setUp()
        cache.clear()


BGG_THING_RESPONSE = """
<items>
  <item type="boardgame" id="13">
    <thumbnail>https://cf.geekdo-images.com/thumb.jpg</thumbnail>
    <image>https://cf.geekdo-images.com/original.jpg</image>
    <link type="boardgamedesigner" id="11" value="Klaus Teuber" />
    <link type="boardgameartist" id="11" value="Klaus Teuber" />
    <link type="boardgameartist" id="12" value="Michael Menzel" />
    <link type="boardgamepublisher" id="37" value="KOSMOS" />
    <link type="boardgamepublisher" id="3" value="Catan Studio" />
  </item>
</items>
"""


class BoardGameExtrasTests(YamtrackApiTestCase):
    """Validate BGG images, creators and companies."""

    def setUp(self):
        """Clear cached provider data between tests."""
        super().setUp()
        cache.clear()


class UnsupportedExtrasTests(YamtrackApiTestCase):
    """Validate that unsupported media types and sources are rejected."""
