from django.contrib.auth import get_user_model
from django.test import TestCase

from catalog.models import Kind, Work
from social import privacy


class LinkRevokeTests(TestCase):
    """A link-only address that was taken back stays dead."""

    def test_new_key_after_sharing_again(self):
        """Turning link sharing off and on gives a different address."""
        user = get_user_model().objects.create_user(username="a")
        work = Work.objects.create(title="Dune", kind=Kind.values[0])
        privacy.set_entry(user, work, privacy.ENTRY, "link")
        old = privacy.link_key(user.pk, "work", work.pk)
        privacy.set_entry(user, work, privacy.ENTRY, "friends")
        privacy.set_entry(user, work, privacy.ENTRY, "link")
        self.assertFalse(privacy.has_link(user, "work", work.pk, old))
