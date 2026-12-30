import json
from unittest.mock import MagicMock, patch

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from django.urls import reverse
from django_celery_results.models import TaskResult

from integrations import tasks

from .base import YamtrackApiTestCase
from .schema_validation import assert_response_matches_schema

IMPORTS = {
    "api_me_import_source_goodreads": ("import_goodreads", "goodreads.csv"),
    "api_me_import_source_hltb": ("import_hltb", "hltb.csv"),
    "api_me_import_source_imdb": ("import_imdb", "imdb.csv"),
    "api_me_import_source_netflix": ("import_netflix", "netflix.csv"),
    "api_me_import_source_trakt_export": ("import_trakt", "trakt.zip"),
    "api_me_import_source_yamtrack": ("import_yamtrack", "yamtrack.csv"),
}


class ImportFileTests(YamtrackApiTestCase):
    """Tests for the file import endpoints."""

    def _post(self, url_name, data, headers=None):
        """Post a multipart body to an import endpoint."""
        response = self.client.post(
            reverse(url_name),
            data=data,
            **(self.auth_headers if headers is None else headers),
        )
        assert_response_matches_schema(self, response)
        return response

    def _file(self, name):
        return SimpleUploadedFile(name, b"media_id,title\n1,Movie\n")

    def test_post_queues_the_import_of_the_uploaded_file(self):
        """Each endpoint should queue its task for the user with the file."""
        for url_name, (task_name, filename) in IMPORTS.items():
            with (
                self.subTest(url_name=url_name),
                patch(f"integrations.tasks.{task_name}.delay") as delay,
            ):
                delay.return_value = MagicMock(id="task-1")

                response = self._post(
                    url_name,
                    {"file": self._file(filename), "mode": "overwrite"},
                )

                self.assertEqual(response.status_code, 202)
                self.assertEqual(response.json(), {"task_id": "task-1"})
                delay.assert_called_once()
                kwargs = delay.call_args.kwargs
                self.assertEqual(kwargs["user_id"], self.user1.id)
                self.assertEqual(kwargs["mode"], "overwrite")
                self.assertEqual(kwargs["file"].name, filename)

    def test_post_defaults_to_the_new_mode(self):
        """A missing mode should import only the new items, like the web UI default."""
        with patch("integrations.tasks.import_yamtrack.delay") as delay:
            delay.return_value = MagicMock(id="task-1")

            response = self._post(
                "api_me_import_source_yamtrack",
                {"file": self._file("yamtrack.csv")},
            )

        self.assertEqual(response.status_code, 202)
        self.assertEqual(delay.call_args.kwargs["mode"], "new")

    def test_post_rejects_a_missing_file_or_invalid_mode(self):
        """A missing file or an unknown mode should return 400 without queueing."""
        bodies = {
            "no file": {"mode": "new"},
            "invalid mode": {"file": self._file("yamtrack.csv"), "mode": "merge"},
        }
        for label, body in bodies.items():
            with (
                self.subTest(label),
                patch("integrations.tasks.import_yamtrack.delay") as delay,
            ):
                response = self._post("api_me_import_source_yamtrack", body)

                self.assertEqual(response.status_code, 400)
                delay.assert_not_called()

    def test_post_requires_authentication(self):
        """Requests without a valid token should return 401 and queue nothing."""
        for url_name, (task_name, filename) in IMPORTS.items():
            for headers in ({}, self.invalid_auth_headers):
                with (
                    self.subTest(url_name=url_name, headers=headers),
                    patch(f"integrations.tasks.{task_name}.delay") as delay,
                ):
                    response = self._post(
                        url_name,
                        {"file": self._file(filename)},
                        headers=headers,
                    )

                    self.assertEqual(response.status_code, 401)
                    delay.assert_not_called()


ACCOUNT_IMPORTS = {
    "api_me_import_source_anilist_public": ("import_anilist", "username"),
    "api_me_import_source_kitsu": ("import_kitsu", "user_id"),
    "api_me_import_source_mal": ("import_mal", "username"),
    "api_me_import_source_steam": ("import_steam", "user_id"),
    "api_me_import_source_trakt_public": ("import_trakt", "username"),
}


class ImportAccountTests(YamtrackApiTestCase):
    """Tests for the account import endpoints."""

    def _post(self, url_name, body, headers=None):
        """Post a JSON body to an import endpoint."""
        return self.call_api(
            "post",
            url_name,
            payload=body,
            headers=self.auth_headers if headers is None else headers,
        )

    @override_settings(TRAKT_API="client-id")
    def test_post_queues_the_import_of_the_account(self):
        """Each endpoint should queue its task for the user with the account."""
        for url_name, (task_name, field) in ACCOUNT_IMPORTS.items():
            with (
                self.subTest(url_name=url_name),
                patch(f"integrations.tasks.{task_name}.delay") as delay,
            ):
                delay.return_value = MagicMock(id="task-1")

                response = self._post(
                    url_name,
                    {field: "someone", "mode": "overwrite"},
                )

                self.assertEqual(response.status_code, 202)
                self.assertEqual(response.json(), {"task_id": "task-1"})
                kwargs = delay.call_args.kwargs
                self.assertEqual(kwargs["username"], "someone")
                self.assertEqual(kwargs["user_id"], self.user1.id)
                self.assertEqual(kwargs["mode"], "overwrite")

    @override_settings(TRAKT_API="client-id")
    def test_post_defaults_to_the_new_mode(self):
        """A missing mode should import only the new items."""
        with patch("integrations.tasks.import_mal.delay") as delay:
            delay.return_value = MagicMock(id="task-1")

            response = self._post("api_me_import_source_mal", {"username": "someone"})

        self.assertEqual(response.status_code, 202)
        self.assertEqual(delay.call_args.kwargs["mode"], "new")

    @override_settings(TRAKT_API="client-id")
    def test_post_rejects_a_missing_account_or_invalid_mode(self):
        """A missing or blank account and an unknown mode should return 400."""
        for url_name, (task_name, field) in ACCOUNT_IMPORTS.items():
            bodies = {
                "no account": {"mode": "new"},
                "blank account": {field: "", "mode": "new"},
                "invalid mode": {field: "someone", "mode": "merge"},
                "the other account field": {
                    ("user_id" if field == "username" else "username"): "someone",
                },
            }
            for label, body in bodies.items():
                with (
                    self.subTest(url_name=url_name, label=label),
                    patch(f"integrations.tasks.{task_name}.delay") as delay,
                ):
                    response = self._post(url_name, body)

                    self.assertEqual(response.status_code, 400)
                    delay.assert_not_called()

    @override_settings(TRAKT_API="")
    def test_post_trakt_requires_the_client_id(self):
        """The Trakt import should return 400 when Trakt isn't configured."""
        with patch("integrations.tasks.import_trakt.delay") as delay:
            response = self._post(
                "api_me_import_source_trakt_public",
                {"username": "someone"},
            )

        self.assertEqual(response.status_code, 400)
        self.assertEqual(
            response.json()["detail"],
            "Trakt client ID is not configured on this server.",
        )
        delay.assert_not_called()

    def test_post_requires_authentication(self):
        """Requests without a valid token should return 401 and queue nothing."""
        for url_name, (task_name, field) in ACCOUNT_IMPORTS.items():
            for headers in ({}, self.invalid_auth_headers):
                with (
                    self.subTest(url_name=url_name, headers=headers),
                    patch(f"integrations.tasks.{task_name}.delay") as delay,
                ):
                    response = self._post(url_name, {field: "someone"}, headers)

                    self.assertEqual(response.status_code, 401)
                    delay.assert_not_called()


class ImportHistoryTests(YamtrackApiTestCase):
    """Tests for the import history endpoints."""

    def _task(self, user, task_id, status, result=None, name="Import from Yamtrack"):
        """Create the stored result of an import task of a user."""
        return TaskResult.objects.create(
            task_id=task_id,
            task_name=name,
            status=status,
            task_kwargs=f"{{'user_id': {user.id}, 'mode': 'new'}}",
            result=None if result is None else json.dumps(result),
            traceback="Traceback: boom" if status == "FAILURE" else None,
        )

    def test_get_lists_only_the_imports_of_the_user(self):
        """The history should not include the imports of other users."""
        self._task(self.user1, "own-task", "SUCCESS", "Imported 2 movies.")
        self._task(self.user2, "other-task", "SUCCESS", "Imported 5 books.")

        response = self.call_api(
            "get",
            "api_me_import_history",
            headers=self.auth_headers,
        )

        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["pagination"]["total"], 1)
        item = data["results"][0]
        self.assertEqual(item["task_id"], "own-task")
        self.assertEqual(item["source"], "yamtrack")
        self.assertEqual(item["status"], "success")
        self.assertEqual(item["summary"], "Imported 2 movies.")
        self.assertIsNone(item["errors"])
        self.assertIsNotNone(item["finished_at"])

    def test_get_does_not_match_the_users_by_id_prefix(self):
        """User 1 should not get the imports of user 12 or 100."""
        other = get_user_model().objects.create_user(
            username="prefix-user",
            id=self.user1.id * 10 + 2,
        )
        self._task(other, "prefix-task", "SUCCESS", "Imported 1 movie.")

        response = self.call_api(
            "get",
            "api_me_import_history",
            headers=self.auth_headers,
        )

        self.assertEqual(response.json()["results"], [])

    def test_get_maps_every_status(self):
        """Each task state should map to the status of the web UI badges."""
        self._task(self.user1, "queued", "PENDING")
        self._task(self.user1, "running", "STARTED")
        self._task(
            self.user1,
            "partial",
            "SUCCESS",
            f"Imported 1 movie. {tasks.ERROR_TITLE} Bad row",
        )
        self._task(
            self.user1,
            "failed",
            "FAILURE",
            {"exc_type": "MediaImportError", "exc_message": ["Invalid CSV file."]},
        )

        response = self.call_api(
            "get",
            "api_me_import_history",
            headers=self.auth_headers,
        )

        by_id = {item["task_id"]: item for item in response.json()["results"]}
        self.assertEqual(by_id["queued"]["status"], "pending")
        self.assertIsNone(by_id["queued"]["finished_at"])
        self.assertEqual(by_id["running"]["status"], "started")
        self.assertIsNone(by_id["running"]["finished_at"])
        self.assertEqual(by_id["partial"]["status"], "success")
        self.assertEqual(by_id["partial"]["summary"], "Imported 1 movie.")
        self.assertEqual(by_id["partial"]["errors"], "Bad row")
        self.assertEqual(by_id["failed"]["status"], "failure")
        self.assertEqual(by_id["failed"]["summary"], "Invalid CSV file.")
        self.assertIsNone(by_id["failed"]["errors"])

    def test_get_does_not_expose_the_traceback_of_a_failure(self):
        """An unexpected failure should return a generic summary, not the traceback."""
        self._task(
            self.user1,
            "crashed",
            "FAILURE",
            {"exc_type": "ValueError", "exc_message": ["secret internal detail"]},
        )

        response = self.call_api(
            "get",
            "api_me_import_history_detail",
            args=("crashed",),
            headers=self.auth_headers,
        )

        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["status"], "failure")
        self.assertEqual(
            data["summary"],
            "Unexpected error occurred while processing the task.",
        )
        self.assertIsNone(data["errors"])
        self.assertNotIn("Traceback", response.content.decode())
        self.assertNotIn("secret internal detail", response.content.decode())

    def test_get_paginates(self):
        """The limit and offset should page through the history."""
        for index in range(3):
            self._task(self.user1, f"task-{index}", "SUCCESS", "Imported 1 movie.")

        response = self.call_api(
            "get",
            "api_me_import_history",
            params={"limit": 2},
            headers=self.auth_headers,
        )

        data = response.json()
        self.assertEqual(data["pagination"]["total"], 3)
        self.assertEqual(len(data["results"]), 2)
        self.assertIsNotNone(data["pagination"]["next"])

    def test_get_detail_returns_the_import_of_the_user(self):
        """The detail should return one import by its task id."""
        self._task(self.user1, "own-task", "SUCCESS", "Imported 2 movies.")

        response = self.call_api(
            "get",
            "api_me_import_history_detail",
            args=("own-task",),
            headers=self.auth_headers,
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["task_id"], "own-task")
        self.assertEqual(response.json()["summary"], "Imported 2 movies.")

    def test_get_detail_returns_404_for_other_users_and_unknown_tasks(self):
        """Tasks of other users should be indistinguishable from missing ones."""
        self._task(self.user2, "other-task", "SUCCESS", "Imported 5 books.")

        for task_id in ("other-task", "missing"):
            with self.subTest(task_id=task_id):
                response = self.call_api(
                    "get",
                    "api_me_import_history_detail",
                    args=(task_id,),
                    headers=self.auth_headers,
                )

                self.assertEqual(response.status_code, 404)

    def test_get_requires_authentication(self):
        """Requests without a valid token should return 401."""
        for url_name, args in (
            ("api_me_import_history", ()),
            ("api_me_import_history_detail", ("any",)),
        ):
            for headers in ({}, self.invalid_auth_headers):
                with self.subTest(url_name=url_name, headers=headers):
                    response = self.call_api(
                        "get",
                        url_name,
                        args=args,
                        headers=headers,
                    )

                    self.assertEqual(response.status_code, 401)
