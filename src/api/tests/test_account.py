from unittest.mock import patch

from django.test import Client
from django.urls import reverse

from .base import YamtrackApiTestCase

PASSWORD = "an-old-Passw0rd"  # noqa: S105
NEW_PASSWORD = "a-new-Passw0rd"  # noqa: S105


class AccountTests(YamtrackApiTestCase):
    """Tests for the account endpoint."""

    def _patch(self, payload):
        return self.call_api(
            "patch",
            "api_me",
            payload=payload,
            headers=self.auth_headers,
        )

    def test_get_returns_the_account(self):
        """The account fields of the authenticated user should be returned."""
        response = self.call_api("get", "api_me", headers=self.auth_headers)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json(),
            {
                "id": self.user1.id,
                "username": "api-test-user1",
                "profile_private": True,
                "is_demo": False,
            },
        )

    def test_patch_updates_only_the_sent_fields(self):
        """Fields that aren't sent should keep their value."""
        response = self._patch({"profile_private": False})

        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.json()["profile_private"])
        self.user1.refresh_from_db()
        self.assertFalse(self.user1.profile_private)
        self.assertEqual(self.user1.username, "api-test-user1")

        response = self._patch({"username": "renamed"})

        self.assertEqual(response.status_code, 200)
        self.user1.refresh_from_db()
        self.assertEqual(self.user1.username, "renamed")
        self.assertFalse(self.user1.profile_private)

    def test_patch_validates_the_username_like_the_web_ui(self):
        """Taken or invalid usernames should return 400 with the form errors."""
        for username in ("api-test-user2", "not valid!", ""):
            with self.subTest(username=username):
                response = self._patch({"username": username})

                self.assertEqual(response.status_code, 400)
                self.assertIn("username", response.json()["errors"])

        self.user1.refresh_from_db()
        self.assertEqual(self.user1.username, "api-test-user1")

    def test_patch_without_known_fields_returns_bad_request(self):
        """Requests that change nothing should return 400 instead of 200."""
        for payload in ({}, {"is_demo": True}, {"user_name": "renamed"}):
            with self.subTest(payload=payload):
                response = self._patch(payload)

                self.assertEqual(response.status_code, 400)
                self.assertEqual(
                    response.json()["detail"],
                    "No valid fields to update.",
                )

    def test_demo_user_cannot_update(self):
        """Demo accounts should get 403."""
        self.user1.is_demo = True
        self.user1.save(update_fields=["is_demo"])

        response = self._patch({"profile_private": False})

        self.assertEqual(response.status_code, 403)
        self.user1.refresh_from_db()
        self.assertTrue(self.user1.profile_private)


class PasswordTests(YamtrackApiTestCase):
    """Tests for the password endpoint."""

    def setUp(self):
        """Give the user a password."""
        super().setUp()
        self.user1.set_password(PASSWORD)
        self.user1.save(update_fields=["password"])

    def _post(self, old_password, new_password):
        return self.call_api(
            "post",
            "api_me_password",
            payload={"old_password": old_password, "new_password": new_password},
            headers=self.auth_headers,
        )

    def test_post_changes_the_password_and_signs_out_web_sessions(self):
        """The password should change, the token keep working, the web log out."""
        web_client = Client()
        web_client.force_login(self.user1)
        self.assertEqual(web_client.get(reverse("account")).status_code, 200)

        response = self._post(PASSWORD, NEW_PASSWORD)

        self.assertEqual(response.status_code, 204)
        self.user1.refresh_from_db()
        self.assertTrue(self.user1.check_password(NEW_PASSWORD))
        self.assertEqual(
            self.call_api("get", "api_me", headers=self.auth_headers).status_code,
            200,
        )
        self.assertEqual(web_client.get(reverse("account")).status_code, 302)

    def test_post_rejects_a_wrong_old_password(self):
        """A wrong old password should return 400."""
        response = self._post("wrong", NEW_PASSWORD)

        self.assertEqual(response.status_code, 400)
        self.assertIn("old_password", response.json()["errors"])
        self.user1.refresh_from_db()
        self.assertTrue(self.user1.check_password(PASSWORD))

    def test_post_runs_the_password_validators(self):
        """A weak new password should return 400 under `new_password`."""
        response = self._post(PASSWORD, "123")

        self.assertEqual(response.status_code, 400)
        errors = response.json()["errors"]
        self.assertIn("new_password", errors)
        self.assertNotIn("new_password2", errors)

    def test_demo_user_cannot_change_the_password(self):
        """Demo accounts should get 403."""
        self.user1.is_demo = True
        self.user1.save(update_fields=["is_demo"])

        response = self._post(PASSWORD, NEW_PASSWORD)

        self.assertEqual(response.status_code, 403)
        self.user1.refresh_from_db()
        self.assertTrue(self.user1.check_password(PASSWORD))


class TokenTests(YamtrackApiTestCase):
    """Tests for the token endpoint."""

    def test_post_replaces_the_token(self):
        """The new token should work and the old one stop working."""
        old_headers = self.auth_headers

        response = self.call_api("post", "api_me_token", headers=old_headers)

        self.assertEqual(response.status_code, 200)
        token = response.json()["token"]
        self.user1.refresh_from_db()
        self.assertEqual(token, self.user1.token)
        self.assertEqual(
            self.call_api("get", "api_me", headers=old_headers).status_code,
            401,
        )
        self.assertEqual(
            self.call_api(
                "get",
                "api_me",
                headers={"HTTP_X_API_KEY": token},
            ).status_code,
            200,
        )


class SearchCacheTests(YamtrackApiTestCase):
    """Tests for the search cache endpoint."""

    @patch("api.views.account.cache.delete_pattern", return_value=3)
    def test_delete_clears_the_search_cache(self, delete_pattern):
        """The cached searches should be deleted and counted."""
        response = self.call_api(
            "delete",
            "api_me_search_cache",
            headers=self.auth_headers,
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"deleted": 3})
        delete_pattern.assert_called_once_with("search_*")
