"""Actions answer htmx with a refreshed status line and a toast trigger."""

import json

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from app.models import Item
from catalog.models import Kind, Work
from social import wants


class HtmxActions(TestCase):
    """The work page actions update in place."""

    def setUp(self):
        """Log in a user and create a game."""
        self.user = get_user_model().objects.create_user("u", password="p")  # noqa: S106
        self.client.force_login(self.user)
        item = Item.objects.create(
            media_id="1", source="manual", media_type="game", title="G", image="x"
        )
        self.work = Work.objects.create(kind=Kind.GAME, title="G", item=item)

    def test_add_answers_with_the_status_line_and_a_toast(self):
        """An htmx add returns the refreshed block and a saved trigger."""
        resp = self.client.post(
            reverse("ml_want_add", args=[self.work.id]),
            {"next": "/ml/work/1/"},
            HTTP_HX_REQUEST="true",
        )
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'id="where"')
        self.assertContains(resp, "Remove from wants")
        self.assertEqual(json.loads(resp["HX-Trigger"]), {"ml:saved": "Added to wants"})
        self.assertTrue(wants.is_wanted(self.user, self.work))

    def test_remove_answers_with_plan_again(self):
        """After removing, the block offers Plan again."""
        wants.add_want(self.user, self.work)
        resp = self.client.post(
            reverse("ml_want_remove", args=[self.work.id]), HTTP_HX_REQUEST="true"
        )
        self.assertContains(resp, "Add to wants")

    def test_plain_post_still_redirects(self):
        """Without htmx the action redirects as before."""
        resp = self.client.post(reverse("ml_want_add", args=[self.work.id]))
        self.assertEqual(resp.status_code, 302)

    def test_base_page_loads_the_feedback_script(self):
        """Every page carries the toast and palette script."""
        page = self.client.get(reverse("ml_wants"))
        self.assertContains(page, "js/ml-feedback.js")
