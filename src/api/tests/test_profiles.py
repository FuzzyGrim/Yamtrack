from drf_spectacular.generators import SchemaGenerator

from app.models import MediaTypes

from .base import YamtrackApiTestCase
from .helpers import check_media_structure, check_pagination_structure


class PublicProfileTests(YamtrackApiTestCase):
    """Tests for the public profile endpoints."""

    def _make_public(self, user):
        user.profile_private = False
        user.save(update_fields=["profile_private"])

    def _write_note(self, media):
        media.notes = "secret diary"
        media.save(update_fields=["notes"])

    def _get_media(self, media_type, headers=None, params=None):
        return self.call_api(
            "get",
            "api_user_media_type_list",
            args=("api-test-user1", media_type),
            params=params,
            headers=headers,
        )

    def test_public_profile_is_visible_without_authentication(self):
        """Anyone should read the username and media types of a public profile."""
        self._make_public(self.user1)

        response = self.call_api("get", "api_user_profile", args=("api-test-user1",))

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["username"], "api-test-user1")
        self.assertEqual(
            payload["enabled_media_types"],
            self.user1.get_enabled_media_types(),
        )

    def test_public_media_list_hides_the_lists(self):
        """Others should get the media of a public profile, without its lists."""
        self._make_public(self.user1)

        for headers in (None, self.auth_headers2):
            with self.subTest(authenticated=headers is not None):
                response = self._get_media(MediaTypes.MOVIE.value, headers)

                self.assertEqual(response.status_code, 200)
                payload = response.json()
                check_pagination_structure(
                    self,
                    payload["pagination"],
                    total=len(self.movie_medias),
                )
                for media in payload["results"]:
                    check_media_structure(self, media)
                    self.assertEqual(media["lists"], [])

    def test_owner_media_list_shows_the_lists(self):
        """The owner should see their lists, as on the media list endpoint."""
        response = self._get_media(MediaTypes.MOVIE.value, self.auth_headers)

        self.assertEqual(response.status_code, 200)
        list_ids = [
            media_list["list_id"]
            for media in response.json()["results"]
            for media_list in media["lists"]
        ]
        self.assertIn(self.lists_by_name["favorites"].id, list_ids)

    def test_public_media_list_hides_the_notes(self):
        """Only the owner should read the notes of the media of a public profile."""
        self._make_public(self.user1)
        movie = self.movie_medias[0]
        self._write_note(movie)

        for headers, expected in (
            (None, None),
            (self.auth_headers2, None),
            (self.auth_headers, "secret diary"),
        ):
            with self.subTest(headers=headers):
                response = self._get_media(MediaTypes.MOVIE.value, headers)

                self.assertEqual(response.status_code, 200)
                notes = {
                    media["consumption_id"]: media["notes"]
                    for media in response.json()["results"]
                }
                self.assertEqual(notes[movie.id], expected)

    def test_public_media_list_does_not_search_the_notes(self):
        """Only the owner should find the media of a public profile by its notes."""
        self._make_public(self.user1)
        movie = self.movie_medias[0]
        self._write_note(movie)

        for headers, search, expected in (
            (None, "secret", []),
            (self.auth_headers2, "secret", []),
            (self.auth_headers, "secret", [movie.id]),
            (None, movie.item.title, [movie.id]),
        ):
            with self.subTest(headers=headers, search=search):
                response = self._get_media(
                    MediaTypes.MOVIE.value,
                    headers,
                    {"search": search},
                )

                self.assertEqual(response.status_code, 200)
                self.assertEqual(
                    [media["consumption_id"] for media in response.json()["results"]],
                    expected,
                )

    def test_private_profile_returns_not_found_except_to_its_owner(self):
        """Private profiles should look like missing users to others."""
        for url_name, args in (
            ("api_user_profile", ("api-test-user1",)),
            ("api_user_media_type_list", ("api-test-user1", MediaTypes.MOVIE.value)),
        ):
            for headers in (None, self.auth_headers2):
                with self.subTest(url_name=url_name, authenticated=bool(headers)):
                    response = self.call_api(
                        "get", url_name, args=args, headers=headers
                    )

                    self.assertEqual(response.status_code, 404)
                    self.assertEqual(response.json()["detail"], "User not found.")

            with self.subTest(url_name=url_name, owner=True):
                response = self.call_api(
                    "get",
                    url_name,
                    args=args,
                    headers=self.auth_headers,
                )

                self.assertEqual(response.status_code, 200)

    def test_unknown_user_returns_not_found(self):
        """Missing users should return 404."""
        response = self.call_api("get", "api_user_profile", args=("nobody",))

        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.json()["detail"], "User not found.")

    def test_disabled_media_type_returns_not_found_except_to_its_owner(self):
        """Media types the user disabled should only be listed for the owner."""
        self._make_public(self.user1)
        self.user1.movie_enabled = False
        self.user1.save(update_fields=["movie_enabled"])

        response = self._get_media(MediaTypes.MOVIE.value)
        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.json()["detail"], "Media type not found.")

        response = self._get_media(MediaTypes.MOVIE.value, self.auth_headers)
        self.assertEqual(response.status_code, 200)

    def test_invalid_media_type_returns_bad_request(self):
        """Invalid media types should return 400."""
        self._make_public(self.user1)

        response = self.call_api(
            "get",
            "api_user_media_type_list",
            args=("api-test-user1", "invalid"),
        )

        self.assertEqual(response.status_code, 400)

    def test_invalid_token_is_rejected(self):
        """A wrong API key should return 401, as on the other endpoints."""
        self._make_public(self.user1)

        response = self.call_api(
            "get",
            "api_user_profile",
            args=("api-test-user1",),
            headers=self.invalid_auth_headers,
        )

        self.assertEqual(response.status_code, 401)

    def test_schema_documents_optional_authentication(self):
        """The schema should allow anonymous requests and document the 401."""
        paths = SchemaGenerator().get_schema(request=None, public=True)["paths"]

        for path in (
            "/api/v1/users/{username}/",
            "/api/v1/users/{username}/media/{media_type}/",
        ):
            with self.subTest(path=path):
                operation = paths[path]["get"]
                self.assertIn({}, operation["security"])
                self.assertIn("401", operation["responses"])
