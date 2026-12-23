"""Link-only sharing, wider comments, list extras, feed, reactions and reminders."""

from django.urls import reverse
from django.utils import timezone

from app.models import Item, MediaTypes, Movie, Sources, Status
from catalog.models import Kind, Work
from ledger.models import Opinion
from lists.models import CustomList
from ownership.models import Entitlement
from social import access, privacy, wants
from social.models import Comment, Notification, Reaction, SharedPlan
from social.tasks import plan_reminders
from social.tests.test_sharing import Base


class LinkAndHoldingTests(Base):
    """Link-only entries and the visibility of copies and wants."""

    def test_link_only(self):
        """Only the address with the key opens it, and it is listed nowhere."""
        self.share("link")
        self.assertEqual(self.page(None).status_code, 404)
        self.assertEqual(self.page(self.friend).status_code, 404)
        url = reverse("ml_shared_work", args=["owner", self.work.id])
        key = privacy.link_key(self.owner.pk, "work", self.work.id)
        self.client.logout()
        self.assertEqual(self.client.get(f"{url}?k={key}").status_code, 200)
        self.assertEqual(self.client.get(f"{url}?k=nonsense").status_code, 404)
        self.assertEqual(self.page(None, "ml_shared", "owner").status_code, 404)
        self.assertEqual(self.page(None, "ml_feed", "owner").status_code, 404)

    def test_holding_can_be_kept_from_the_public_library(self):
        """A private holding leaves the public library; the entry stays."""
        Entitlement.objects.create(
            user=self.owner, work=self.work, store="steam", kind="purchase"
        )
        url = reverse("public_library", args=["owner"])
        self.client.logout()
        self.assertContains(self.client.get(url), "Heat")
        self.share("public")
        self.share("private", "holding")
        self.assertNotContains(self.client.get(url), "Heat")
        self.assertEqual(self.page(None).status_code, 200)

    def test_wants_follow_their_own_audience(self):
        """A want shows as far as the entry, unless it is kept private."""
        self.share("public")
        wants.add_want(self.owner, self.work)
        url = reverse("ml_shared_json", args=["owner"])
        self.client.logout()
        self.assertEqual(self.client.get(url).json()["wants"], ["Heat"])
        self.share("private", "plan")
        self.assertEqual(self.client.get(url).json()["wants"], [])


class CommentAudienceTests(Base):
    """Group and public comments."""

    def add(self, visibility, **extra):
        """Post a comment as the owner."""
        return access.add_comment(
            self.owner, self.work, visibility, visibility=visibility, **extra
        )

    def seen(self, viewer):
        """Return the comment bodies a viewer may read."""
        return {c.body for c in access.visible_comments(viewer, self.work)}

    def test_public_and_group(self):
        """Public reaches strangers; a group only its members."""
        group = privacy.make_group(self.owner, "film club")
        self.add("public")
        self.add("group", group_id=group.pk)
        self.assertEqual(self.seen(self.stranger), {"public"})
        self.assertEqual(self.seen(self.friend), {"public"})
        privacy.set_group_member(self.owner, group.pk, "friend")
        self.assertEqual(self.seen(self.friend), {"public", "group"})
        self.owner.profile_private = True
        self.owner.save()
        self.assertEqual(self.seen(self.stranger), set())

    def test_bad_audience_and_foreign_group_are_refused(self):
        """An unknown audience or someone else's group stores nothing."""
        theirs = privacy.make_group(self.friend, "theirs")
        for visibility, group in (("everyone", None), ("group", theirs.pk)):
            with self.assertRaises(access.Denied):
                self.add(visibility, group_id=group)
        self.assertEqual(Comment.objects.count(), 0)

    def test_reply_notifies_the_author(self):
        """A visible reply leaves a notification."""
        first = self.add("friends")
        access.add_comment(
            self.friend, self.work, "yes", parent=first, visibility="friends"
        )
        self.assertTrue(
            Notification.objects.filter(
                user=self.owner, text__startswith="friend replied"
            ).exists()
        )


class FeedAndReactionTests(Base):
    """Friends feed, reactions, compare and notifications."""

    def test_feed_reaction_and_notification(self):
        """A friend sees the entry, reacts, and the owner hears of it."""
        self.share("friends")
        self.client.force_login(self.friend)
        self.assertContains(self.client.get(reverse("ml_friends_feed")), "Heat")
        url = reverse("ml_react", args=["owner", self.work.id])
        self.client.post(url, {"kind": "like"})
        self.assertEqual(Reaction.objects.get().kind, "like")
        self.assertTrue(
            Notification.objects.filter(
                user=self.owner, text="friend reacted to Heat"
            ).exists()
        )
        self.client.post(url, {"kind": "like"})
        self.assertEqual(Reaction.objects.count(), 0)
        self.client.force_login(self.owner)
        page = self.client.get(reverse("ml_notifications"))
        self.assertContains(page, "friend reacted to Heat")
        self.client.post(reverse("ml_notifications"))
        self.assertFalse(Notification.objects.filter(user=self.owner, read=False))

    def test_cannot_react_to_what_you_cannot_see(self):
        """A stranger gets a 404 and nothing is stored."""
        self.share("friends")
        self.client.force_login(self.stranger)
        url = reverse("ml_react", args=["owner", self.work.id])
        self.assertEqual(self.client.post(url, {"kind": "like"}).status_code, 404)
        self.assertEqual(Reaction.objects.count(), 0)

    def test_compare(self):
        """Common wants and both ratings, for friends only."""
        self.share("friends")
        wants.add_want(self.owner, self.work)
        wants.add_want(self.friend, self.work)
        Opinion.objects.create(user=self.friend, work=self.work, rating=2)
        self.client.force_login(self.friend)
        page = self.client.get(reverse("ml_compare", args=["owner"]))
        self.assertEqual([w.title for w in page.context["both_want"]], ["Heat"])
        self.assertEqual(len(page.context["both_rated"]), 1)
        self.client.force_login(self.stranger)
        response = self.client.get(reverse("ml_compare", args=["owner"]))
        self.assertEqual(response.status_code, 404)


class SharedListTests(Base):
    """Slugs, preview images and each member's standing."""

    def setUp(self):
        """Make a list with one tracked film."""
        super().setUp()
        self.item = Item.objects.create(
            media_id="1",
            source=Sources.MANUAL.value,
            media_type=MediaTypes.MOVIE.value,
            title="Heat",
            image="http://img.test/heat.jpg",
        )
        self.work.item = self.item
        self.work.save()
        Movie.objects.create(
            item=self.item,
            user=self.owner,
            status=Status.COMPLETED.value,
            score=8,
        )
        self.list = CustomList.objects.create(name="Night films", owner=self.owner)
        self.list.add_item(self.item)
        privacy.set_list(self.owner, self.list, "public")

    def test_slug_preview_and_standing(self):
        """The slug address opens; standing shows only once the entry is shared."""
        url = privacy.list_url("owner", self.list)
        self.assertTrue(url.endswith("-night-films"))
        self.client.logout()
        page = self.client.get(url)
        self.assertContains(page, 'property="og:image"')
        self.assertEqual(page.context["items"][0].people, [])
        self.share("public")
        people = self.client.get(url).context["items"][0].people
        self.assertEqual(people[0]["user"], "owner")
        self.assertEqual(people[0]["status"], Status.COMPLETED.value)
        self.share("private", "rating")
        people = self.client.get(url).context["items"][0].people
        self.assertIsNone(people[0]["score"])


class ReminderTests(Base):
    """The daily plan reminder."""

    def test_members_are_told(self):
        """Only work planned for today notifies."""
        plan = SharedPlan.objects.create(owner=self.owner, title="Friday")
        access.add_member(self.owner, plan, "friend")
        item = access.add_item(self.owner, plan, self.work)
        other = Work.objects.create(kind=Kind.MOVIE, title="Ran")
        access.add_item(self.owner, plan, other)
        item.planned_for = timezone.localdate()
        item.save()
        Notification.objects.all().delete()
        self.assertEqual(plan_reminders(), 2)
        self.assertEqual(Notification.objects.count(), 2)
