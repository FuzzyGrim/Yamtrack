"""Plan answers, votes and the calendar stay inside the plan's members."""

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from apikeys.models import ApiKey
from apikeys.scopes import CALENDAR_SCOPE
from catalog.models import Kind, Work
from social.models import PlanMember, PlanRsvp, PlanVote, SharedPlan


class PlanAnswerTests(TestCase):
    """Owner a, member b, outsider c."""

    def setUp(self):
        """One plan with two works."""
        make = get_user_model().objects.create_user
        self.a, self.b, self.c = (make(n, password="x") for n in "abc")  # noqa: S106
        self.plan = SharedPlan.objects.create(owner=self.a, title="Friday")
        PlanMember.objects.create(plan=self.plan, user=self.b)
        self.first, self.second = (
            self.plan.items.create(
                work=Work.objects.create(kind=Kind.MOVIE, title=title),
                added_by=self.a,
                planned_for="2027-01-02",
            )
            for title in ("Heat", "Ronin")
        )

    def post(self, name, **data):
        """Post to a plan URL."""
        return self.client.post(reverse(name, args=[self.plan.id]), data)

    def test_member_votes_and_answers(self):
        """Votes rank works and toggle off; the answer is replaced."""
        self.client.force_login(self.b)
        self.post("ml_plan_vote", item=self.second.id)
        self.post("ml_plan_rsvp", answer="maybe")
        self.post("ml_plan_rsvp", answer="in")
        self.post("ml_plan_rsvp", answer="bogus")
        page = self.client.get(reverse("ml_plan", args=[self.plan.id]))
        self.assertEqual(list(page.context["items"]), [self.second, self.first])
        self.assertEqual(PlanRsvp.objects.get().answer, "in")
        self.post("ml_plan_vote", item=self.second.id)
        self.assertFalse(PlanVote.objects.exists())

    def test_outsider_and_anonymous_change_nothing(self):
        """No votes or answers from outside the plan."""
        for user in (self.c, None):
            self.client.logout()
            if user:
                self.client.force_login(user)
            self.post("ml_plan_vote", item=self.first.id)
            self.post("ml_plan_rsvp", answer="in")
        self.assertFalse(PlanVote.objects.exists())
        self.assertFalse(PlanRsvp.objects.exists())

    def test_vote_cannot_reach_another_plan(self):
        """An item id from someone else's plan is refused."""
        mine = SharedPlan.objects.create(owner=self.c, title="Mine")
        self.client.force_login(self.c)
        self.client.post(
            reverse("ml_plan_vote", args=[mine.id]), {"item": self.first.id}
        )
        self.assertFalse(PlanVote.objects.exists())

    def test_calendar_follows_the_token(self):
        """Each token sees only its owner's plans; a wrong token sees nothing."""

        def feed(token):
            return self.client.get(reverse("ml_plans_ics", args=[token]))

        def key(user):
            return ApiKey.issue(user, "cal", [CALENDAR_SCOPE])[1]

        self.assertContains(feed(key(self.b)), "Heat (Friday)")
        self.assertNotContains(feed(key(self.c)), "Heat")
        self.assertEqual(feed("wrong").status_code, 401)
