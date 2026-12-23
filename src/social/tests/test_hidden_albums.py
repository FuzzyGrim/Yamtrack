from django.contrib.auth import get_user_model
from django.contrib.auth.models import AnonymousUser
from django.test import TestCase
from django.utils import timezone

from catalog.models import Kind, Work
from listens.models import Listen, Release
from social import privacy


class HiddenAlbumTests(TestCase):
    """A hidden album stays out of the public music pages."""

    def test_listens_of_a_hidden_album_are_dropped(self):
        """The owner still sees it, a visitor does not."""
        user = get_user_model().objects.create_user(username="a")
        work = Work.objects.create(title="Secret", kind=Kind.values[0])
        Release.objects.create(user=user, title="Secret", key="secret", work=work)
        Listen.objects.create(
            user=user,
            listened_at=timezone.now(),
            artist="X",
            track="Y",
            release="Secret",
            name_key="x|y",
        )
        privacy.set_entry(user, work, privacy.ENTRY, "private")
        everything = Listen.objects.filter(user=user)
        seen = privacy.public_listens(user, AnonymousUser(), everything)
        self.assertEqual(seen.count(), 0)
        self.assertEqual(privacy.public_listens(user, user, everything).count(), 1)
