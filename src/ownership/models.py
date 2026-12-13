"""Ownership: Possession, Entitlement and Availability are never merged."""

# ruff: noqa: DJ008
from django.conf import settings
from django.db import models
from django.db.models import Q


class Possession(models.Model):
    """A physical copy or local file."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    work = models.ForeignKey(
        "catalog.Work", on_delete=models.CASCADE, related_name="possessions"
    )
    form = models.CharField(max_length=40)
    location = models.CharField(max_length=120, blank=True, default="")
    condition = models.CharField(max_length=40, blank=True, default="")
    barcode = models.CharField(max_length=40, blank=True, default="")
    acquired_on = models.DateField(null=True, blank=True)
    price = models.DecimalField(max_digits=9, decimal_places=2, null=True, blank=True)
    currency = models.CharField(max_length=3, blank=True, default="")
    notes = models.TextField(blank=True, default="")
    disposed_on = models.DateField(null=True, blank=True)


class Entitlement(models.Model):
    """A right to access: purchase, key, free claim, subscription, family share."""

    class Kind(models.TextChoices):
        """Kinds of entitlement."""

        PURCHASE = "purchase", "Purchase"
        KEY = "key", "Key"
        FREE_CLAIM = "free_claim", "Free claim"
        FREE_TO_PLAY = "free_to_play", "Free to play"
        SUBSCRIPTION = "subscription", "Subscription"
        FAMILY_SHARE = "family_share", "Family share"

    class Status(models.TextChoices):
        """Lifecycle of an entitlement."""

        ACTIVE = "active", "Active"
        EXPIRED = "expired", "Expired"
        REVOKED = "revoked", "Revoked"

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    work = models.ForeignKey(
        "catalog.Work", on_delete=models.CASCADE, related_name="entitlements"
    )
    store = models.CharField(max_length=40)
    account = models.CharField(max_length=80, blank=True, default="")
    kind = models.CharField(max_length=16, choices=Kind.choices)
    status = models.CharField(
        max_length=8, choices=Status.choices, default=Status.ACTIVE
    )
    acquired_on = models.DateField(null=True, blank=True)
    price = models.DecimalField(max_digits=9, decimal_places=2, null=True, blank=True)
    currency = models.CharField(max_length=3, blank=True, default="")
    source = models.CharField(max_length=40, default="manual")
    source_ref = models.CharField(max_length=120, blank=True, default="")
    notes = models.TextField(blank=True, default="")

    class Meta:
        """Model options."""

        constraints = [
            models.UniqueConstraint(
                fields=["user", "source", "source_ref"],
                condition=~Q(source_ref=""),
                name="ownership_entitlement_idempotent",
            ),
        ]


class Availability(models.Model):
    """A mirror row from a server or service. Not ownership."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    work = models.ForeignKey(
        "catalog.Work", on_delete=models.CASCADE, related_name="availability"
    )
    system = models.CharField(max_length=40)
    system_item_id = models.CharField(max_length=120)
    last_seen = models.DateTimeField()

    class Meta:
        """Model options."""

        constraints = [
            models.UniqueConstraint(
                fields=["user", "system", "system_item_id"],
                name="ownership_availability_unique",
            ),
        ]
