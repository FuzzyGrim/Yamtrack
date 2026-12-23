import io

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse
from PIL import Image


class AccountTests(TestCase):
    """Theme, profile photo and sub-accounts."""

    def setUp(self):
        """Log in a main account."""
        self.model = get_user_model()
        self.main = self.model.objects.create_user("main", password="pw-Strong-12")  # noqa: S106
        self.client.login(username="main", password="pw-Strong-12")  # noqa: S106

    def test_theme_is_saved_and_applied(self):
        """A known theme is stored and shows on the page; an unknown one is not."""
        self.client.post(reverse("set_theme"), {"theme": "nord"})
        self.main.refresh_from_db()
        self.assertEqual(self.main.theme, "nord")
        self.assertContains(self.client.get(reverse("account")), 'data-theme="nord"')
        self.client.post(reverse("set_theme"), {"theme": "x"})
        self.main.refresh_from_db()
        self.assertEqual(self.main.theme, "nord")

    def test_a_public_profile_shows_its_photo_to_visitors(self):
        """Signed out, the photo loads for a public profile and no other."""
        url = reverse("avatar", args=["main"])
        buf = io.BytesIO()
        Image.new("RGB", (50, 50), "red").save(buf, "PNG")
        self.client.post(
            reverse("upload_avatar"),
            {"avatar": SimpleUploadedFile("a.png", buf.getvalue(), "image/png")},
        )
        self.client.logout()
        self.model.objects.filter(username="main").update(profile_private=False)
        self.assertEqual(self.client.get(url).status_code, 200)
        self.model.objects.filter(username="main").update(profile_private=True)
        self.assertEqual(self.client.get(url).status_code, 404)

    def test_a_linked_photo_is_not_copied(self):
        """A link is kept as it is; an upload or Remove replaces it."""
        url = reverse("upload_avatar")
        self.client.post(url, {"avatar_url": "/static/me.png"})
        self.main.refresh_from_db()
        self.assertEqual(self.main.avatar_url, "/static/me.png")
        self.assertIsNone(self.main.avatar)
        self.assertContains(self.client.get(reverse("account")), 'src="/static/me.png"')
        for bad in ("javascript:alert(1)", "//elsewhere.test/x.png", "me.png"):
            self.client.post(url, {"avatar_url": bad})
            self.main.refresh_from_db()
            self.assertEqual(self.main.avatar_url, "/static/me.png", bad)
        self.client.post(url, {"remove": "1", "avatar_url": "/static/me.png"})
        self.main.refresh_from_db()
        self.assertEqual(self.main.avatar_url, "")

    def test_avatar_upload_is_resized_and_private(self):
        """A photo becomes a square JPEG; strangers cannot read it."""
        buf = io.BytesIO()
        Image.new("RGB", (600, 300), "red").save(buf, "PNG")
        self.client.post(
            reverse("upload_avatar"),
            {"avatar": SimpleUploadedFile("a.png", buf.getvalue(), "image/png")},
        )
        got = self.client.get(reverse("avatar", args=["main"]))
        self.assertEqual(Image.open(io.BytesIO(got.content)).size, (256, 256))
        self.model.objects.create_user("other", password="pw-Strong-12")  # noqa: S106
        self.client.login(username="other", password="pw-Strong-12")  # noqa: S106
        self.assertEqual(
            self.client.get(reverse("avatar", args=["main"])).status_code, 404
        )
        self.client.post(
            reverse("upload_avatar"), {"avatar": SimpleUploadedFile("a.txt", b"nope")}
        )
        self.assertFalse(self.model.objects.get(username="other").avatar)

    def test_household_profile_without_a_login(self):
        """No password makes a profile that can be switched into, not signed into."""
        self.client.post(reverse("add_sub_account"), {"username": "gran"})
        gran = get_user_model().objects.get(username="gran")
        self.assertFalse(gran.has_usable_password())
        self.client.post(reverse("switch_account", args=["gran"]))
        self.assertEqual(int(self.client.session["_auth_user_id"]), gran.pk)

    def test_sub_account_hierarchy_and_switching(self):
        """The main account adds a child, switches in and back; a child stays down."""
        self.client.post(
            reverse("add_sub_account"), {"username": "kid", "password": "pw-Strong-12"}
        )
        kid = self.model.objects.get(username="kid")
        self.assertEqual(kid.parent, self.main)
        self.client.post(reverse("switch_account", args=["kid"]))
        self.assertContains(self.client.get(reverse("account")), "Back to main account")
        self.client.post(reverse("switch_back"))
        self.assertContains(self.client.get(reverse("account")), "kid")
        self.client.logout()
        self.client.login(username="kid", password="pw-Strong-12")  # noqa: S106
        self.assertEqual(
            self.client.post(reverse("switch_account", args=["main"])).status_code, 404
        )
        self.assertEqual(self.client.post(reverse("switch_back")).status_code, 404)
