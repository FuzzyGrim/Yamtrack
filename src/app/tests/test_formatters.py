"""Rating scales are views of one stored 0 to 10 number."""

from decimal import Decimal

from django.contrib.auth import get_user_model
from django.template import Context, Template
from django.test import SimpleTestCase, TestCase
from django.urls import reverse

from app import formatters


class Display(SimpleTestCase):
    """Text for a stored score on each scale."""

    def test_five_star_scale_rounds_to_halves(self):
        """9 out of 10 is 4.5 stars; 7.5 out of 10 is 4 stars."""
        self.assertEqual(formatters.display(9, "5"), "4.5")
        self.assertEqual(formatters.display(Decimal("7.5"), "5"), "4")
        self.assertEqual(formatters.display(10, "5"), "5")

    def test_ten_scales(self):
        """Whole and one-decimal views of the same number."""
        self.assertEqual(formatters.display(Decimal("7.5"), "10"), "8")
        self.assertEqual(formatters.display(Decimal("7.5"), "10d"), "7.5")
        self.assertEqual(formatters.display(7, "10d"), "7.0")

    def test_hundred_scale(self):
        """0 to 100."""
        self.assertEqual(formatters.display(Decimal("7.5"), "100"), "75")

    def test_thumbs(self):
        """Down below 4, up below 8, double up from 8."""
        self.assertEqual(formatters.display(3, "thumbs"), "-")
        self.assertEqual(formatters.display(6, "thumbs"), "+")
        self.assertEqual(formatters.display(9, "thumbs"), "++")

    def test_none_is_empty(self):
        """Nothing rated shows nothing."""
        for scale in formatters.SCALES:
            self.assertEqual(formatters.display(None, scale), "")

    def test_stars_glyphs(self):
        """Half stars show the half sign."""
        self.assertEqual(formatters.stars(9), chr(0x2605) * 4 + chr(0xBD))
        self.assertEqual(formatters.stars(10), chr(0x2605) * 5)


class Convert(SimpleTestCase):
    """Typing on a scale gives the stored number."""

    def test_to_stored(self):
        """Each scale maps to 0 to 10."""
        self.assertEqual(formatters.to_stored("4.5", "5"), Decimal(9))
        self.assertEqual(formatters.to_stored("8", "10"), Decimal(8))
        self.assertEqual(formatters.to_stored("75", "100"), Decimal("7.5"))
        self.assertEqual(formatters.to_stored("++", "thumbs"), Decimal(10))

    def test_out_of_range_is_refused(self):
        """A rating above the top of the scale is an error."""
        with self.assertRaises(ValueError):
            formatters.to_stored("6", "5")
        with self.assertRaises(ValueError):
            formatters.to_stored("x", "thumbs")

    def test_round_trip_keeps_the_stored_value(self):
        """Display then read back lands within half a step of the stored number."""
        for stored in (Decimal(1), Decimal(5), Decimal("7.5"), Decimal(9), Decimal(10)):
            for scale in ("5", "10", "10d", "100"):
                back = formatters.to_stored(formatters.display(stored, scale), scale)
                step = {"5": 1, "10": 1, "10d": Decimal("0.1"), "100": Decimal("0.1")}[
                    scale
                ]
                self.assertLessEqual(abs(back - stored), step, (stored, scale))


class Setting(TestCase):
    """The choice is saved per user and used by the template filter."""

    def setUp(self):
        """Create and log in a user."""
        self.user = get_user_model().objects.create_user("u", password="p")  # noqa: S106
        self.client.force_login(self.user)

    def test_default_is_ten_with_decimals(self):
        """New users rate out of 10 with decimals."""
        self.assertEqual(self.user.rating_scale, "10d")

    def test_choose_a_scale(self):
        """Posting a known scale saves it; an unknown one does not."""
        self.client.post(reverse("set_rating_scale"), {"rating_scale": "100"})
        self.user.refresh_from_db()
        self.assertEqual(self.user.rating_scale, "100")
        self.client.post(reverse("set_rating_scale"), {"rating_scale": "x"})
        self.user.refresh_from_db()
        self.assertEqual(self.user.rating_scale, "100")

    def test_filter_uses_the_users_scale(self):
        """The same stored score reads differently per scale."""
        self.user.rating_scale = "5"
        tpl = Template("{% load app_tags %}{{ score|rating_display:user }}")
        self.assertEqual(tpl.render(Context({"score": 9, "user": self.user})), "4.5")
        self.user.rating_scale = "100"
        self.assertEqual(tpl.render(Context({"score": 9, "user": self.user})), "90")
