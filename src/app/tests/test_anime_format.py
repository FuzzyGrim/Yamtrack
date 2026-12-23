"""Anime format facet: shows, films and specials."""

from unittest import mock

from django.test import TestCase
from django.urls import reverse

from app import anime_format
from app.models import Anime, Item, MediaTypes, Sources, Status
from users.models import User


class AnimeFormatTests(TestCase):
    """The Anime list splits shows from films and specials."""

    def setUp(self):
        """Create one show, one film and one OVA."""
        self.user = User.objects.create_user(username="fan", password="x")  # noqa: S106
        self.items = {}
        for media_id, fmt in (("1", "Anime"), ("2", "Movie"), ("3", "OVA")):
            item = Item.objects.create(
                media_id=media_id,
                source=Sources.MAL.value,
                media_type=MediaTypes.ANIME.value,
                title=f"Title {fmt}",
                image="x",
                format=fmt,
            )
            Anime.objects.create(
                item=item, user=self.user, status=Status.PLANNING.value
            )
            self.items[fmt] = item

    def test_kind_mapping(self):
        """MAL formats fall into show or movie; specials go under their show."""
        self.assertEqual(anime_format.kind("Anime"), "show")
        self.assertEqual(anime_format.kind(""), "show")
        self.assertEqual(anime_format.kind("Movie"), "movie")
        self.assertEqual(anime_format.kind("OVA"), "show")

    def test_list_filter(self):
        """?kind= keeps only that kind of anime."""
        self.client.force_login(self.user)
        url = reverse("medialist", args=[self.user.username, MediaTypes.ANIME.value])
        page = self.client.get(url, {"kind": "movie", "layout": "list"})
        self.assertContains(page, "Title Movie")
        self.assertNotContains(page, "Title Anime")
        page = self.client.get(url, {"kind": "show", "layout": "list"})
        self.assertContains(page, "Title Anime")
        self.assertContains(page, "Title OVA")
        self.assertNotContains(page, "Title Movie")

    def test_fill_stores_the_mal_format(self):
        """fill() writes the provider format onto items that lack it."""
        Item.objects.filter(media_type="anime").update(format="")
        meta = {"details": {"format": "Movie"}}
        with mock.patch("app.providers.services.get_media_metadata", return_value=meta):
            self.assertEqual(anime_format.fill(), 3)
        self.assertEqual(Item.objects.filter(format="Movie").count(), 3)


class AnimeMoviesLinkTests(TestCase):
    """The Movies page points at anime films."""

    def test_count(self):
        """Only the Movies page counts, and only films."""
        from app.views import _anime_movie_count  # noqa: PLC0415

        user = User.objects.create_user(username="am", password="x")  # noqa: S106
        item = Item.objects.create(
            media_id="1",
            source=Sources.MAL.value,
            media_type=MediaTypes.ANIME.value,
            title="Film",
            image="x",
            format="Movie",
        )
        Anime.objects.create(item=item, user=user, status=Status.COMPLETED.value)
        self.assertEqual(_anime_movie_count(user, "movie"), 1)
        self.assertEqual(_anime_movie_count(user, "anime"), 0)
