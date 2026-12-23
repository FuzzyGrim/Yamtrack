"""Works, diary, wants, copies, events and exports over the REST API."""

from django.contrib.auth import get_user_model
from django.urls import reverse
from rest_framework.test import APITestCase

from catalog.models import Kind, Work
from ownership.models import Possession


class WorksApiTests(APITestCase):
    """Each route answers for its owner only and refuses bad input."""

    def setUp(self):
        """Two users and one work."""
        users = get_user_model().objects
        self.me = users.create_user("api-a")
        self.other = users.create_user("api-b")
        self.work = Work.objects.create(kind=Kind.MOVIE, title="Arrival")
        self.client.credentials(HTTP_X_API_KEY=self.me.token)

    def test_log_rate_diary_and_detail(self):
        """A log lands in the diary; a rating shows on the work."""
        url = reverse("api_work_log", args=[self.work.pk])
        bad = self.client.post(url, {"rating": "4.2"}, format="json")
        self.assertEqual(bad.status_code, 400)
        done = self.client.post(url, {"rating": "4.5", "review": "ok"}, format="json")
        self.assertEqual(done.status_code, 201, done.content)
        rated = self.client.put(
            reverse("api_work_rating", args=[self.work.pk]),
            {"rating": "3"},
            format="json",
        )
        self.assertEqual(rated.status_code, 200, rated.content)

        entry = self.client.get(reverse("api_diary")).json()["results"][0]
        self.assertEqual((entry["rating"], entry["review"]), ("4.5", "ok"))
        detail = self.client.get(reverse("api_work_detail", args=[self.work.pk]))
        self.assertEqual(detail.json()["rating"], "3.0")
        found = self.client.get(reverse("api_works"), {"q": "arri"}).json()
        self.assertEqual(found["results"][0]["id"], self.work.pk)
        self.assertEqual(
            self.client.get(reverse("api_work_detail", args=[999])).status_code, 404
        )

        self.client.credentials(HTTP_X_API_KEY=self.other.token)
        self.assertEqual(self.client.get(reverse("api_diary")).json()["results"], [])

    def test_wants_and_copies_are_private(self):
        """Another user cannot change my copy."""
        wants = reverse("api_wants")
        body = {"work_id": self.work.pk, "priority": 2}
        self.assertEqual(self.client.post(wants, body, format="json").status_code, 201)
        self.assertEqual(self.client.post(wants, body, format="json").status_code, 200)
        self.assertEqual(len(self.client.get(wants).json()["results"]), 1)

        copy = self.client.post(
            reverse("api_library_possessions"),
            {"work_id": self.work.pk, "form": "disc"},
            format="json",
        )
        self.assertEqual(copy.status_code, 201, copy.content)
        url = reverse("api_library_possession", args=[copy.json()["id"]])
        self.assertEqual(
            len(self.client.get(reverse("api_rip_queue")).json()["results"]), 1
        )

        self.client.credentials(HTTP_X_API_KEY=self.other.token)
        self.assertEqual(self.client.delete(url).status_code, 404)
        self.client.credentials(HTTP_X_API_KEY=self.me.token)
        gone = self.client.patch(url, {"disposed_on": "2026-01-02"}, format="json")
        self.assertEqual(gone.json()["disposed_on"], "2026-01-02")
        self.assertEqual(self.client.delete(url).status_code, 204)
        self.assertFalse(Possession.objects.exists())
        want = reverse("api_want_detail", args=[self.work.pk])
        self.assertEqual(self.client.delete(want).status_code, 204)

    def test_events_lists_plugins_and_exports(self):
        """The remaining reads answer and unknown exports are 404."""
        made = self.client.post(
            reverse("api_sports_events"),
            {"title": "Final", "starts_at": "2026-05-01T18:00:00Z"},
            format="json",
        )
        self.assertEqual(made.status_code, 201, made.content)
        listed = self.client.get(reverse("api_sports_events")).json()
        self.assertEqual(listed["results"][0]["title"], "Final")
        for name in ("api_catch_up", "api_videos", "api_plugins"):
            with self.subTest(route=name):
                self.assertEqual(self.client.get(reverse(name)).status_code, 200)
        for kind in ("csv", "jsonl", "letterboxd", "goodreads", "mal-anime"):
            with self.subTest(export=kind):
                url = reverse("api_export", args=[kind])
                self.assertEqual(self.client.get(url).status_code, 200)
        self.assertEqual(
            self.client.get(reverse("api_export", args=["nope"])).status_code, 404
        )
