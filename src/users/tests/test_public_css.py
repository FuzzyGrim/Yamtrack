"""The public stylesheet: opt-in, allowlisted, scoped and only on the owner's pages."""

from django.test import TestCase
from django.urls import reverse

from users import stylesheet
from users.forms import UserUpdateForm
from users.models import User


class ScopeTests(TestCase):
    """What the sanitiser accepts and refuses."""

    def test_rules_are_scoped(self):
        """Every selector ends up under the profile box."""
        self.assertEqual(
            stylesheet.scope("h1, .ml-rec > a { color: #fff; --x: calc(1px + 2px) }"),
            "#ml-profile h1, #ml-profile .ml-rec > a "
            "{ color: #fff; --x: calc(1px + 2px); }",
        )

    def test_hostile_css_is_refused(self):
        """Breakouts, loads, escapes and ways out of the box."""
        for css in (
            "</style><script>alert(1)</script>",
            "@import url(x);",
            "a { background: url(data:x) }",
            "a { background: URL(x) }",
            "a { background: \\75rl(x) }",
            "a { background: image-set(x) }",
            "a { position: fixed }",
            "a { width: expression(alert(1)) }",
            "~ div { color: red }",
            "a + b { color: red }",
            "input[value^=a] { color: red }",
            "a { color: red } trailing",
            "a { color: red; } /* c */",
            "a { color: rgb( }",
        ):
            with self.subTest(css=css), self.assertRaises(ValueError):
                stylesheet.scope(css)


class PublicCssPageTests(TestCase):
    """Where the stylesheet is served."""

    def setUp(self):
        """Create two users, one with a stylesheet."""
        self.user = User.objects.create_user(
            username="joy",
            password="x",  # noqa: S106
            public_css="h1 { color: red }",
        )
        User.objects.create_user(username="ann", password="x", profile_private=False)  # noqa: S106

    def test_private_profile_serves_nothing(self):
        """An anonymous visitor gets a 404."""
        page = self.client.get(reverse("public_home", args=["joy"]))
        self.assertEqual(page.status_code, 404)

    def test_only_the_owners_pages_get_it(self):
        """A public profile is styled; another user's page is not."""
        self.user.profile_private = False
        self.user.save()
        page = self.client.get(reverse("public_home", args=["joy"]))
        self.assertContains(page, "#ml-profile h1 { color: red; }")
        # The page content itself is inside the box.
        body = page.content.decode()
        self.assertLess(body.index('id="ml-profile"'), body.index("Recently tracked"))
        other = self.client.get(reverse("public_home", args=["ann"]))
        self.assertNotContains(other, "ml-profile")

    def test_bad_stored_css_is_not_served(self):
        """The check runs again when rendering."""
        self.user.profile_private = False
        self.user.public_css = "</style><script>x</script>"
        self.user.save()
        page = self.client.get(reverse("public_home", args=["joy"]))
        self.assertNotContains(page, "<script>x")

    def test_form_refuses_bad_css(self):
        """Saving reports the problem."""
        form = UserUpdateForm(
            {"username": "joy", "public_css": "a { position: fixed }"},
            instance=self.user,
        )
        self.assertFalse(form.is_valid())
        self.assertIn("public_css", form.errors)
