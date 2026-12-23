"""Friends, plans, sports, relations, profile and preferences over the API."""

from django.contrib.auth import get_user_model
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APITestCase

from catalog.models import Kind, Work
from relations.models import Franchise
from sports.models import Event


class SocialApiTests(APITestCase):
    """Friends see what they were given; strangers do not."""

    def setUp(self):
        """Two users and two works."""
        users = get_user_model().objects
        self.me = users.create_user("s-a")
        self.other = users.create_user("s-b")
        self.work = Work.objects.create(kind=Kind.MOVIE, title="Dune")
        self.sequel = Work.objects.create(kind=Kind.MOVIE, title="Dune 2")
        self.as_user(self.me)

    def as_user(self, user):
        """Switch the API key."""
        self.client.credentials(HTTP_X_API_KEY=user.token)

    def test_friend_plan_and_privacy(self):
        """A plan is invisible until its owner adds a friend."""
        asked = self.client.post(
            reverse("api_friends"), {"username": "s-b"}, format="json"
        )
        self.assertEqual(asked.status_code, 201, asked.content)
        plan = self.client.post(
            reverse("api_plans"), {"title": "Night"}, format="json"
        ).json()["id"]
        url = reverse("api_plan", args=[plan])
        self.as_user(self.other)
        self.assertEqual(self.client.get(url).status_code, 404)
        accept = reverse("api_friend_accept", args=[asked.json()["id"]])
        self.assertEqual(self.client.post(accept).status_code, 200)
        self.as_user(self.me)
        members = reverse("api_plan_members", args=[plan])
        self.client.post(members, {"username": "s-b"}, format="json")
        item = self.client.post(
            reverse("api_plan_items", args=[plan]),
            {"work_id": self.work.pk},
            format="json",
        )
        self.assertEqual(item.status_code, 201, item.content)
        self.as_user(self.other)
        vote = reverse("api_plan_item_action", args=[plan, item.json()["id"], "vote"])
        self.assertEqual(self.client.post(vote).status_code, 200)
        self.assertEqual(self.client.get(url).json()["items"][0]["votes"], 1)

    def test_attendance_relations_and_franchise(self):
        """Attendance, a link and a franchise move; no nesting inside itself."""
        event = Event.objects.create(title="Final", starts_at=timezone.now())
        url = reverse("api_sports_attendance", args=[event.pk])
        put = self.client.put(url, {"status": "watched"}, format="json")
        self.assertEqual(put.status_code, 200, put.content)
        made = self.client.post(
            reverse("api_relations"),
            {
                "from_work_id": self.work.pk,
                "to_work_id": self.sequel.pk,
                "type": "sequel",
            },
            format="json",
        )
        self.assertEqual(made.status_code, 201, made.content)
        node = Franchise.objects.create(name="Dune")
        moved = self.client.patch(
            reverse("api_franchise_detail", args=[node.pk]),
            {"parent_id": node.pk},
            format="json",
        )
        self.assertEqual(moved.status_code, 400)

    def test_me_profile_and_backup(self):
        """Preferences change, tokens are not echoed, only admins back up."""
        url = reverse("api_me")
        changed = self.client.patch(
            url,
            {"progress_bar": False, "notification_urls": "json://localhost"},
            format="json",
        )
        self.assertEqual(changed.status_code, 200, changed.content)
        self.assertNotIn("notification_urls", changed.json())
        self.me.profile_private = True
        self.me.save()
        self.as_user(self.other)
        profile = reverse("api_user_profile", args=["s-a"])
        self.assertEqual(self.client.get(profile).status_code, 404)
        self.assertEqual(self.client.post(reverse("api_backup")).status_code, 403)
