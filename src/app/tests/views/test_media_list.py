from django.conf import settings
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import translation
from django.utils.html import escape

from app.models import (
    TV,
    Item,
    MediaTypes,
    Movie,
    Season,
    Sources,
    Status,
)
from app.templatetags import app_tags
from users.forms import UserUpdateForm


class MediaListViewTests(TestCase):
    """Test the media list view."""

    def setUp(self):
        """Create a user and log in."""
        self.credentials = {"username": "test", "password": "12345"}
        self.external_credentials = {
            "username": "test2",
            "password": "12345",
            "profile_private": True,
        }
        self.user = get_user_model().objects.create_user(**self.credentials)
        self.external_user = get_user_model().objects.create_user(
            **self.external_credentials
        )
        self.client.login(**self.credentials)

        movies_id = ["278", "238", "129", "424", "680"]
        num_completed = 3
        for i in range(1, 6):
            item = Item.objects.create(
                media_id=movies_id[i - 1],
                source=Sources.TMDB.value,
                media_type=MediaTypes.MOVIE.value,
                title=f"Test Movie {i}",
                image="http://example.com/image.jpg",
            )
            status = (
                Status.COMPLETED.value
                if i < num_completed
                else Status.IN_PROGRESS.value
            )
            Movie.objects.create(
                item=item,
                user=self.user,
                status=status,
                progress=1 if i < num_completed else 0,
                score=i,
            )

    def test_media_list_view(self):
        """Test the media list view displays media items."""
        response = self.client.get(
            reverse("medialist", args=[self.user.username, MediaTypes.MOVIE.value])
        )

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "app/media_list.html")

        self.assertIn("media_list", response.context)
        self.assertEqual(response.context["media_list"].paginator.count, 5)

        self.assertIn("sort_choices", response.context)
        self.assertIn("status_choices", response.context)
        self.assertEqual(response.context["media_type"], MediaTypes.MOVIE.value)
        self.assertEqual(
            response.context["media_type_plural"],
            app_tags.media_type_readable_plural(MediaTypes.MOVIE.value).lower(),
        )

    def test_empty_media_list_labels_use_singular_and_plural(self):
        """The empty state uses a singular title and plural description."""
        self.addCleanup(translation.deactivate)
        media_type = MediaTypes.COMIC.value

        for language, _name in settings.LANGUAGES:
            self.user.language = language
            self.user.save()

            response = self.client.get(
                reverse("medialist", args=[self.user.username, media_type])
            )

            with translation.override(language):
                expected_title = translation.gettext(
                    "No %(media_type_label)s Tracked Yet"
                ) % {
                    "media_type_label": escape(
                        app_tags.media_type_readable(media_type)
                    ),
                }
                expected_description = translation.gettext(
                    "Start tracking your %(media_type_plural)s to keep a record of "
                    "what you've %(past_verb)s."
                ) % {
                    "media_type_plural": escape(
                        app_tags.media_type_readable_plural(media_type)
                    ),
                    "past_verb": escape(app_tags.media_past_verb(media_type)),
                }

            with self.subTest(language=language):
                self.assertEqual(response.status_code, 200)
                self.assertContains(response, expected_title)
                self.assertContains(response, expected_description)

    def test_media_list_with_filters(self):
        """Test the media list view with filters."""
        response = self.client.get(
            reverse("medialist", args=[self.user.username, MediaTypes.MOVIE.value])
            + "?status=Completed&sort=score&layout=table",
        )

        self.assertEqual(response.status_code, 200)

        self.assertEqual(
            response.context["current_status"],
            Status.COMPLETED.value,
        )
        self.assertEqual(response.context["current_sort"], "score")
        self.assertEqual(response.context["current_layout"], "table")

        self.assertEqual(response.context["media_list"].paginator.count, 2)

        self.user.refresh_from_db()
        self.assertEqual(self.user.movie_status, Status.COMPLETED.value)
        self.assertEqual(self.user.movie_sort, "score")
        self.assertEqual(self.user.movie_layout, "table")

    def test_media_list_search_is_escaped_in_alpine_state(self):
        """Test the search param can't break out of the x-data JS string."""
        payload = "x', y: alert(document.domain), z: '"
        response = self.client.get(
            reverse("medialist", args=[self.user.username, MediaTypes.MOVIE.value]),
            {"search": payload},
        )

        self.assertEqual(response.status_code, 200)
        content = response.content.decode()
        self.assertNotIn(escape(payload), content)
        self.assertIn(
            "search: 'x\\u0027, y: alert(document.domain), z: \\u0027'",
            content,
        )

    def test_media_list_htmx_request(self):
        """Test the media list view with HTMX request."""
        response = self.client.get(
            reverse("medialist", args=[self.user.username, MediaTypes.MOVIE.value])
            + "?layout=grid",
            headers={"hx-request": "true"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "app/components/media_grid_items.html")

        response = self.client.get(
            reverse("medialist", args=[self.user.username, MediaTypes.MOVIE.value])
            + "?layout=table",
            headers={"hx-request": "true"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "app/components/media_table_items.html")

    def test_media_list_soft_navigation_returns_full_page(self):
        """Soft-navigation body swaps (after an edit modal) get the full page."""
        response = self.client.get(
            reverse("medialist", args=[self.user.username, MediaTypes.MOVIE.value]),
            headers={"hx-request": "true", "x-soft-navigation": "true"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "app/media_list.html")

    def test_public_media_list_ignores_invalid_filters(self):
        """Test invalid public filters fall back to the target user's preferences."""
        self.external_user.profile_private = False
        self.external_user.save(update_fields=["profile_private"])

        response = self.client.get(
            reverse(
                "medialist", args=[self.external_user.username, MediaTypes.MOVIE.value]
            )
            + "?status=invalid&sort=bad_field&layout=invalid",
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.context["current_status"], self.external_user.movie_status
        )
        self.assertEqual(
            response.context["current_sort"], self.external_user.movie_sort
        )
        self.assertEqual(
            response.context["current_layout"], self.external_user.movie_layout
        )

    def test_anonymous_user_can_view_public_media_list(self):
        """Test anonymous users can view public media lists."""
        self.external_user.profile_private = False
        self.external_user.save(update_fields=["profile_private"])
        self.client.logout()

        response = self.client.get(
            reverse(
                "medialist", args=[self.external_user.username, MediaTypes.MOVIE.value]
            )
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn("media_list", response.context)

    def test_profile_private_defaults_to_true(self):
        """Test new users have private profiles by default."""
        user = get_user_model().objects.create_user(
            username="private-default",
        )

        self.assertTrue(user.profile_private)

    def test_private_media_list(self):
        """Test the private media list view."""
        response = self.client.get(
            reverse(
                "medialist", args=[self.external_user.username, MediaTypes.MOVIE.value]
            )
        )
        self.assertEqual(response.status_code, 404)

        form = UserUpdateForm(
            data={"username": "test2", "profile_private": False},
            instance=self.external_user,
        )
        self.assertTrue(form.is_valid(), form.errors)
        external_user = form.save()
        external_user.refresh_from_db()

        response = self.client.get(
            reverse(
                "medialist", args=[self.external_user.username, MediaTypes.MOVIE.value]
            )
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn("media_list", response.context)

    def test_only_the_owner_can_search_notes(self):
        """Visitors must not find out what the private notes contain."""
        Movie.objects.filter(item__media_id="278").update(notes="secret diary")
        self.user.profile_private = False
        self.user.save()
        url = reverse("medialist", args=[self.user.username, MediaTypes.MOVIE.value])

        response = self.client.get(url, {"search": "secret"})
        self.assertEqual(response.context["media_list"].paginator.count, 1)

        self.client.logout()
        response = self.client.get(url, {"search": "secret"})
        self.assertEqual(response.context["media_list"].paginator.count, 0)

        self.client.login(**self.external_credentials)
        response = self.client.get(url, {"search": "secret"})
        self.assertEqual(response.context["media_list"].paginator.count, 0)
        response = self.client.get(url, {"search": "Test Movie 1"})
        self.assertEqual(response.context["media_list"].paginator.count, 1)


class SeasonListSpecialsTests(TestCase):
    """Test specials visibility on the season list and home page."""

    def setUp(self):
        """Create a show with a regular season and a special."""
        self.credentials = {"username": "test", "password": "12345"}
        self.user = get_user_model().objects.create_user(**self.credentials)
        self.client.login(**self.credentials)

        tv_item = Item.objects.create(
            media_id="1668",
            source=Sources.TMDB.value,
            media_type=MediaTypes.TV.value,
            title="Friends",
            image="http://example.com/image.jpg",
        )
        self.tv = TV(
            item=tv_item,
            user=self.user,
            status=Status.IN_PROGRESS.value,
        )
        TV.save_base(self.tv)

        for season_number in (0, 1):
            season_item = Item.objects.create(
                media_id="1668",
                source=Sources.TMDB.value,
                media_type=MediaTypes.SEASON.value,
                title="Friends",
                image="http://example.com/image.jpg",
                season_number=season_number,
            )
            Season.save_base(
                Season(
                    item=season_item,
                    user=self.user,
                    related_tv=self.tv,
                    status=Status.IN_PROGRESS.value,
                ),
            )

    def _listed_season_numbers(self, response):
        """Return the season numbers shown in the response."""
        return {media.item.season_number for media in response.context["media_list"]}

    def test_season_list_includes_specials_by_default(self):
        """Specials are listed as seasons for users that include them."""
        response = self.client.get(
            reverse("medialist", args=[self.user.username, MediaTypes.SEASON.value])
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(self._listed_season_numbers(response), {0, 1})

    def test_season_list_hides_excluded_specials(self):
        """Specials are hidden from the season list when excluded."""
        self.user.include_specials = False
        self.user.save(update_fields=["include_specials"])

        response = self.client.get(
            reverse("medialist", args=[self.user.username, MediaTypes.SEASON.value])
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(self._listed_season_numbers(response), {1})

    def test_home_hides_excluded_specials(self):
        """Specials are hidden from the home page when excluded."""
        self.user.include_specials = False
        self.user.save(update_fields=["include_specials"])

        response = self.client.get(reverse("home"))

        self.assertEqual(response.status_code, 200)
        in_progress_section = next(
            section
            for section in response.context["home_sections"]
            if section["key"] == Status.IN_PROGRESS.value
        )
        seasons = in_progress_section["media_types"][MediaTypes.SEASON.value]["items"]
        self.assertEqual(
            {media.item.season_number for media in seasons},
            {1},
        )
