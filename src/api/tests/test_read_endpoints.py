from django.urls import reverse
from django.utils import timezone

from apikeys.models import ApiKey
from catalog.models import Work
from listens.models import Listen
from ownership.models import Availability, Entitlement, Possession
from relations.models import Franchise, FranchiseMembership, Relation

from .base import YamtrackApiTestCase
from .schema_validation import assert_response_matches_schema


class ReadEndpointTests(YamtrackApiTestCase):
    """Listens, music, library and relation endpoints."""

    def setUp(self):
        """Create one row of each kind for both users."""
        super().setUp()
        self.book = Work.objects.create(kind="book", title="Book")
        self.film = Work.objects.create(kind="movie", title="Film")
        for user in (self.user1, self.user2):
            Listen.objects.create(
                user=user,
                listened_at=timezone.now(),
                artist="A",
                track="T",
                name_key="a t",
            )
            Entitlement.objects.create(
                user=user, work=self.book, store="gog", kind="purchase"
            )
            Possession.objects.create(user=user, work=self.book, form="disc")
            Availability.objects.create(
                user=user,
                work=self.book,
                system="jellyfin",
                system_item_id="1",
                last_seen=timezone.now(),
            )
        Relation.objects.create(
            from_work=self.book, to_work=self.film, type="adaptation"
        )
        self.franchise = Franchise.objects.create(name="Saga")
        FranchiseMembership.objects.create(franchise=self.franchise, work=self.film)

    def get(self, name, *args, query="", headers=None):
        """GET a route and check the body against the schema."""
        response = self.client.get(
            reverse(name, args=args) + query, **(headers or self.auth_headers)
        )
        self.assertEqual(response.status_code, 200, response.content)
        assert_response_matches_schema(self, response)
        return response.json()

    def test_lists_only_own_rows(self):
        """Each list should return the caller's row and nobody else's."""
        for name in (
            "api_listens",
            "api_library_entitlements",
            "api_library_possessions",
            "api_library_availability",
        ):
            with self.subTest(route=name):
                self.assertEqual(self.get(name)["pagination"]["total"], 1)

    def test_music_stats_and_top(self):
        """Stats count listens; unlinked listens have no top entry."""
        self.assertEqual(self.get("api_music_stats")["listen_count"], 1)
        self.assertEqual(self.get("api_music_top", "tracks")["results"], [])
        response = self.client.get(
            reverse("api_music_top", args=["x"]), **self.auth_headers
        )
        self.assertEqual(response.status_code, 404)

    def test_relations_and_franchises(self):
        """Relations show the other work from either end."""
        out = self.get("api_work_relations", self.book.id)["results"][0]
        back = self.get("api_work_relations", self.film.id)["results"][0]
        self.assertEqual((out["direction"], out["work"]["title"]), ("out", "Film"))
        self.assertEqual((back["direction"], back["work"]["title"]), ("in", "Book"))
        self.assertEqual(self.get("api_franchises")["pagination"]["total"], 1)
        detail = self.get("api_franchise_detail", self.franchise.id)
        self.assertEqual(detail["works"][0]["title"], "Film")

    def test_key_without_the_scope_is_refused(self):
        """A listens key reads listens but not the library."""
        _key, plaintext = ApiKey.issue(self.user1, "k")
        headers = {"HTTP_X_API_KEY": plaintext}
        self.get("api_listens", headers=headers)
        for name in ("api_library_entitlements", "api_media_list", "api_lists"):
            with self.subTest(route=name):
                response = self.client.get(reverse(name), **headers)
                self.assertEqual(response.status_code, 403)
