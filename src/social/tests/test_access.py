"""Friends, plans and comments: who can see and change what."""

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from catalog.models import Kind, Work
from social import access
from social.models import Comment, SharedPlan


def make(name):
    """Create a user."""
    return get_user_model().objects.create_user(name, password="x")  # noqa: S106


class AccessTests(TestCase):
    """Query-layer authorization."""

    def setUp(self):
        """Three users and a work."""
        self.a, self.b, self.c = make("a"), make("b"), make("c")
        self.work = Work.objects.create(kind=Kind.MOVIE, title="Heat")

    def befriend(self, x, y):
        """Make x and y friends."""
        row = access.request_friend(x, y.username)
        access.accept_friend(y, row.id)

    def test_only_recipient_accepts(self):
        """A third party cannot accept someone else's request."""
        row = access.request_friend(self.a, "b")
        with self.assertRaises(access.Denied):
            access.accept_friend(self.c, row.id)
        with self.assertRaises(access.Denied):
            access.accept_friend(self.a, row.id)
        access.accept_friend(self.b, row.id)
        self.assertEqual(access.friend_ids(self.a), {self.b.id})

    def test_mutual_request_accepts(self):
        """Asking someone who already asked you makes you friends."""
        access.request_friend(self.a, "b")
        row = access.request_friend(self.b, "a")
        self.assertEqual(row.status, "accepted")

    def test_comment_visibility(self):
        """Private stays private; friends see friend-visible comments only."""
        self.befriend(self.a, self.b)
        access.add_comment(self.a, self.work, "secret")
        access.add_comment(self.a, self.work, "hello", visibility="friends")
        seen_b = [c.body for c in access.visible_comments(self.b, self.work)]
        seen_c = [c.body for c in access.visible_comments(self.c, self.work)]
        self.assertEqual(seen_b, ["hello"])
        self.assertEqual(seen_c, [])

    def test_reply_needs_visibility(self):
        """You cannot reply to a comment you cannot see."""
        hidden = access.add_comment(self.a, self.work, "secret")
        with self.assertRaises(access.Denied):
            access.add_comment(self.c, self.work, "peek", parent=hidden)

    def test_plan_membership(self):
        """Only the owner adds friends; non-members cannot see the plan."""
        self.befriend(self.a, self.b)
        plan = SharedPlan.objects.create(owner=self.a, title="Fri")
        with self.assertRaises(access.Denied):
            access.add_member(self.a, plan, "c")
        access.add_member(self.a, plan, "b")
        with self.assertRaises(access.Denied):
            access.add_member(self.b, plan, "b")
        access.add_item(self.b, plan, self.work)
        self.assertEqual(plan.items.count(), 1)
        with self.assertRaises(access.Denied):
            access.get_plan(self.c, plan.id)
        with self.assertRaises(access.Denied):
            access.add_item(self.c, plan, self.work)


class ViewTests(TestCase):
    """The pages enforce the same rules."""

    def test_stranger_cannot_open_plan(self):
        """A non-member is bounced from the plan page."""
        owner, other = make("o"), make("s")
        plan = SharedPlan.objects.create(owner=owner, title="Mine")
        self.client.force_login(other)
        response = self.client.get(reverse("ml_plan", args=[plan.id]))
        self.assertRedirects(response, reverse("ml_social"))

    def test_comment_post_and_escape(self):
        """Posting stores the comment and HTML is escaped on the page."""
        user = make("u")
        work = Work.objects.create(kind=Kind.MOVIE, title="W")
        self.client.force_login(user)
        url = reverse("ml_comments", args=[work.id])
        self.client.post(url, {"body": "<script>x</script>"})
        self.assertEqual(Comment.objects.count(), 1)
        page = self.client.get(url).content.decode()
        self.assertNotIn("<script>x", page)
        self.assertIn("&lt;script&gt;", page)
