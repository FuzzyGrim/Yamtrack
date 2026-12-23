"""Sharing fails closed, and the pages built on it."""

from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.auth.models import AnonymousUser
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from app.models import Item, MediaTypes, Movie, Sources, Status
from catalog import merge
from catalog.models import Kind, Work
from ledger.models import Experience, Opinion
from lists.models import CustomList
from social import access, privacy
from social.models import EntryShare, FriendGroup, ListShare, PlanRsvp, SharedPlan


def make(name, **extra):
    """Create a user."""
    return get_user_model().objects.create_user(name, password="x", **extra)  # noqa: S106


class Base(TestCase):
    """An owner with a public profile, a friend, and a stranger."""

    def setUp(self):
        """Create the people and one rated work."""
        self.owner = make("owner", profile_private=False)
        self.friend, self.stranger = make("friend"), make("stranger")
        row = access.request_friend(self.owner, "friend")
        access.accept_friend(self.friend, row.id)
        self.work = Work.objects.create(kind=Kind.MOVIE, title="Heat")
        Opinion.objects.create(
            user=self.owner, work=self.work, rating=4, review_md="secret words"
        )

    def page(self, viewer, name="ml_shared_work", *args):
        """Fetch a sharing page as a viewer."""
        self.client.logout()
        if viewer:
            self.client.force_login(viewer)
        args = args or ("owner", self.work.id)
        return self.client.get(reverse(name, args=args))

    def share(self, audience, field="entry", group=None):
        """Share the work."""
        privacy.set_entry(self.owner, self.work, field, audience, group)


class VisibilityTests(Base):
    """Who sees a shared entry."""

    def codes(self):
        """Status codes for a visitor, a stranger and a friend."""
        return [self.page(v).status_code for v in (None, self.stranger, self.friend)]

    def test_default_is_private(self):
        """No share row, nothing to see, not even for friends."""
        self.assertEqual(self.codes(), [404, 404, 404])
        self.assertEqual(self.page(None, "ml_shared", "owner").status_code, 404)
        self.assertEqual(self.page(None, "ml_feed", "owner").status_code, 404)

    def test_friends_and_public(self):
        """Friends only stays with friends; public reaches everyone."""
        self.share("friends")
        self.assertEqual(self.codes(), [404, 404, 200])
        self.share("public")
        self.assertEqual(self.codes(), [200, 200, 200])

    def test_private_profile_blocks_strangers(self):
        """Public on a private profile reaches friends only."""
        self.share("public")
        self.owner.profile_private = True
        self.owner.save()
        self.assertEqual(self.codes(), [404, 404, 200])

    def test_group(self):
        """A group share needs membership, and dies with the group."""
        group = privacy.make_group(self.owner, "Cinema")
        self.share("group", group=group.pk)
        self.assertEqual(self.page(self.friend).status_code, 404)
        privacy.set_group_member(self.owner, group.pk, "friend")
        self.assertEqual(self.page(self.friend).status_code, 200)
        privacy.delete_group(self.owner, group.pk)
        self.assertEqual(self.page(self.friend).status_code, 404)

    def test_group_is_mine_and_friends_only(self):
        """Strangers cannot be grouped and another user's group cannot be used."""
        group = privacy.make_group(self.owner, "Cinema")
        with self.assertRaises(access.Denied):
            privacy.set_group_member(self.owner, group.pk, "stranger")
        with self.assertRaises(access.Denied):
            privacy.set_entry(self.stranger, self.work, "entry", "group", group.pk)
        self.assertFalse(EntryShare.objects.exists())

    def test_field_can_be_narrower(self):
        """Public entry with friends-only words."""
        self.share("public")
        self.share("friends", field="review")
        self.assertNotContains(self.page(None), "secret words")
        self.assertContains(self.page(self.friend), "secret words")
        self.assertNotContains(self.page(None, "ml_feed", "owner"), "secret words")

    def test_field_alone_shows_nothing(self):
        """A field share without an entry share opens nothing."""
        self.share("public", field="review")
        self.assertEqual(privacy.visible_fields(self.owner, AnonymousUser()), {})

    def test_save_form(self):
        """The work page form stores and clears the choice."""
        self.client.force_login(self.owner)
        url = reverse("ml_visibility", args=[self.work.id])
        self.client.post(url, {"entry": "friends", "review": "private"})
        self.assertEqual(EntryShare.objects.count(), 2)
        self.client.post(url, {"entry": "", "review": ""})
        self.assertFalse(EntryShare.objects.exists())
        self.assertContains(
            self.client.get(reverse("ml_work", args=[self.work.id])), 'id="visibility"'
        )

    def test_merge_keeps_the_more_private(self):
        """Merging duplicates never widens who can see."""
        other = Work.objects.create(kind=Kind.MOVIE, title="Heat ")
        self.share("public")
        privacy.set_entry(self.owner, other, "entry", "private")
        merge.merge(self.work, other)
        self.assertEqual(EntryShare.objects.get().audience, "private")


class OlderPublicPageTests(Base):
    """An explicit private mark also leaves the pages that were public before."""

    def setUp(self):
        """Track the work, so it shows on the public home and list."""
        super().setUp()
        item = Item.objects.create(
            media_id="949",
            source=Sources.TMDB.value,
            media_type=MediaTypes.MOVIE.value,
            title="Heat",
            image="http://example.com/a.jpg",
        )
        with patch("app.providers.services.get_media_metadata") as meta:
            meta.return_value = {"max_progress": 1}
            Movie.objects.create(
                item=item,
                user=self.owner,
                status=Status.COMPLETED.value,
                notes="tracker words",
            )
        self.work.item = item
        self.work.save()
        self.pages = [
            reverse("public_home", args=["owner"]),
            reverse("public_llms", args=["owner"]),
            reverse("medialist", args=["owner", "movie"]),
        ]

    def test_private_mark_hides(self):
        """Home, llms.txt and the list drop the title."""
        for url in self.pages:
            self.assertContains(self.client.get(url), "Heat")
        self.share("private")
        for url in self.pages:
            self.assertNotContains(self.client.get(url), "Heat<")
            self.assertNotContains(self.client.get(url), "tracker words")
        self.assertNotContains(self.client.get(self.pages[1]), "Heat (")

    def test_private_words_blank(self):
        """The title stays, the words go."""
        self.share("public")
        self.share("private", field="review")
        response = self.client.get(self.pages[0])
        self.assertContains(response, "Heat")
        self.assertNotContains(response, "tracker words")

    def test_private_rating_blank(self):
        """A private rating leaves the older pages too."""
        self.share("public")
        self.share("private", field="rating")
        medias = list(Movie.objects.filter(user=self.owner))
        medias[0].score = 8
        privacy.blank_words(self.owner, self.stranger, medias)
        self.assertIsNone(medias[0].score)


class ListTests(Base):
    """Shared and public lists."""

    def setUp(self):
        """One list with one item."""
        super().setUp()
        self.list = CustomList.objects.create(owner=self.owner, name="Best")
        self.list.add_item(
            Item.objects.create(
                media_id="1",
                source=Sources.TMDB.value,
                media_type=MediaTypes.MOVIE.value,
                title="Ronin",
                image="http://example.com/a.jpg",
            )
        )

    def get(self, viewer, name="ml_shared_list"):
        """Fetch a list page."""
        return self.page(viewer, name, "owner", self.list.id)

    def test_audiences(self):
        """Private by default, then friends, then public with a feed."""
        self.assertEqual(self.get(self.friend).status_code, 404)
        privacy.set_list(self.owner, self.list, "friends")
        self.assertContains(self.get(self.friend), "Ronin")
        self.assertEqual(self.get(None).status_code, 404)
        self.assertEqual(self.get(None, "ml_list_feed").status_code, 404)
        privacy.set_list(self.owner, self.list, "public")
        self.assertContains(self.get(None), "Ronin")
        self.assertContains(self.get(None, "ml_list_feed"), "Ronin")

    def test_only_owner_shares(self):
        """Somebody else gets a 404 and writes nothing."""
        self.client.force_login(self.stranger)
        url = reverse("ml_list_visibility", args=[self.list.id])
        self.assertEqual(self.client.post(url, {"audience": "public"}).status_code, 404)
        self.assertFalse(ListShare.objects.exists())

    def test_form_on_list_page(self):
        """The owner finds the select on the list."""
        self.client.force_login(self.owner)
        response = self.client.get(reverse("list_detail", args=[self.list.id]))
        self.assertContains(response, "Who can read this list")


class TogetherTests(Base):
    """One tap logs an entry for everyone who is in."""

    def setUp(self):
        """Make a plan with the owner and the friend."""
        super().setUp()
        self.plan = SharedPlan.objects.create(owner=self.owner, title="Friday")
        access.add_member(self.owner, self.plan, "friend")
        self.item = access.add_item(self.owner, self.plan, self.work)

    def test_only_those_in(self):
        """Consent is the answer, and a second tap adds nothing."""
        access.set_rsvp(self.owner, self.plan.id, PlanRsvp.Answer.IN)
        access.set_rsvp(self.friend, self.plan.id, PlanRsvp.Answer.MAYBE)
        with self.assertRaises(access.Denied):
            access.log_together(self.friend, self.plan.id, self.item.id)
        with self.assertRaises(access.Denied):
            access.log_together(self.stranger, self.plan.id, self.item.id)
        url = reverse("ml_plan_together", args=[self.plan.id])
        self.client.force_login(self.owner)
        self.client.post(url, {"item": self.item.id})
        self.client.post(url, {"item": self.item.id})
        self.assertEqual(
            list(Experience.objects.values_list("user__username", flat=True)),
            ["owner"],
        )


class TwoUserTests(Base):
    """Two people editing at once stay apart, and the pages stay cheap."""

    def test_same_work_two_users(self):
        """Each keeps their own share and words."""
        privacy.set_entry(self.friend, self.work, "entry", "friends")
        self.share("public")
        self.assertEqual(EntryShare.objects.count(), 2)
        response = self.page(None, "ml_shared_work", "friend", self.work.id)
        self.assertEqual(response.status_code, 404)

    def test_groups_are_per_owner(self):
        """Same group name for two owners."""
        privacy.make_group(self.owner, "Cinema")
        privacy.make_group(self.friend, "Cinema")
        self.assertEqual(FriendGroup.objects.count(), 2)

    def test_shared_page_query_budget(self):
        """The query count does not grow with the number of entries."""

        def count():
            with CaptureQueriesContext(connection) as ctx:
                self.page(None, "ml_shared", "owner")
            return len(ctx)

        self.share("public")
        one = count()
        for i in range(10):
            work = Work.objects.create(kind=Kind.MOVIE, title=f"w{i}")
            privacy.set_entry(self.owner, work, "entry", "public")
        self.assertLessEqual(count(), one)


class PlayingNowTests(Base):
    """Follow per-entry privacy in the playing-now strip of the public home."""

    def setUp(self):
        """Track two films."""
        super().setUp()
        for n, title in enumerate(("Heat", "Ran")):
            item = Item.objects.create(
                media_id=str(n),
                source=Sources.MANUAL.value,
                media_type=MediaTypes.MOVIE.value,
                title=title,
                image="x",
            )
            Movie.objects.create(
                item=item, user=self.owner, status=Status.IN_PROGRESS.value
            )
            if title == "Heat":
                self.work.item = item
                self.work.save()

    def playing(self, viewer, *titles, kind="movie"):
        """Return the titles the public home prints as playing now."""
        items = [
            {
                "kind": kind,
                "title": t,
                "sub": "",
                "artist": "",
                "album": "",
                "source": "TV",
                "art": "",
                "track_id": None,
                "playing": True,
            }
            for t in titles
        ]
        self.client.logout()
        if viewer:
            self.client.force_login(viewer)
        with patch("app.public.live.items", return_value=items):
            response = self.client.get(reverse("public_home", args=["owner"]))
        return [i["title"] for i in response.context["playing"]]

    def test_nothing_hidden_shows_everything(self):
        """With no share rows the strip is unchanged."""
        self.assertEqual(self.playing(None, "Heat", "Unknown"), ["Heat", "Unknown"])

    def test_hidden_entry_and_unmatched_names_are_dropped(self):
        """Friends-only stays with friends; unmatched names fail closed."""
        self.share("friends")
        self.assertEqual(self.playing(None, "Heat", "Ran", "Unknown"), ["Ran"])
        self.assertEqual(self.playing(self.stranger, "HEAT!"), [])
        self.assertEqual(self.playing(self.friend, "Heat"), ["Heat"])
        both = ["Heat", "Unknown"]
        self.assertEqual(self.playing(self.owner, *both), both)
        self.assertEqual(self.playing(None, "Song", kind="music"), [])
