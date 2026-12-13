from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone

from catalog.models import Kind, Work
from ownership import state
from ownership.models import Availability, Entitlement, Possession


class OwnershipTests(TestCase):
    """Ownership rules from the data model."""

    def setUp(self):
        """Create a user and a work."""
        self.user = get_user_model().objects.create_user("u", password="p")  # noqa: S106
        self.work = Work.objects.create(kind=Kind.GAME, title="G")

    def _ent(self, kind, status="active", ref="1"):
        return Entitlement.objects.create(
            user=self.user,
            work=self.work,
            store="steam",
            kind=kind,
            status=status,
            source="steam",
            source_ref=ref,
        )

    def test_purchase_is_owned(self):
        """A purchase counts as owned."""
        self._ent("purchase")
        self.assertTrue(state.state(self.user, self.work)["owned"])

    def test_subscription_and_server_never_owned(self):
        """Subscription access and server presence never mean owned."""
        self._ent("subscription")
        Availability.objects.create(
            user=self.user,
            work=self.work,
            system="jellyfin",
            system_item_id="x",
            last_seen=timezone.now(),
        )
        result = state.state(self.user, self.work)
        self.assertFalse(result["owned"])
        labels = {c["label"] for c in result["chips"]}
        self.assertEqual(labels, {"Via subscription", "On server"})

    def test_revoked_is_previously_owned(self):
        """A revoked purchase is shown as previously owned, not owned."""
        self._ent("purchase", status="revoked")
        result = state.state(self.user, self.work)
        self.assertFalse(result["owned"])
        self.assertEqual(result["chips"][0]["label"], "Previously owned")

    def test_physical_possession(self):
        """A possession is owned; a disposed one is not."""
        Possession.objects.create(user=self.user, work=self.work, form="Blu-ray")
        self.assertTrue(state.state(self.user, self.work)["owned"])
        Possession.objects.update(disposed_on=timezone.now().date())
        self.assertFalse(state.state(self.user, self.work)["owned"])
