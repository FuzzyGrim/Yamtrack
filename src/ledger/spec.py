"""Shared description of what a user export holds."""

from ledger.models import Experience, Opinion, Progress
from ownership.models import Entitlement, Possession

SCHEMA = 1
SUBJECT = ("work", "edition", "part")
DATES = {"acquired_on", "disposed_on"}
DATETIMES = {"started_at", "ended_at", "revoked_at"}
DECIMALS = {"rating", "price"}

EXPERIENCE = [
    "started_at",
    "ended_at",
    "amount",
    "amount_unit",
    "context",
    "source",
    "source_ref",
    "revoked_at",
]
OPINION = ["experience", "rating", "review_md", "spoiler", "liked", "tags", "notes"]
PROGRESS = ["mode", "status", "amount"]
POSSESSION = [
    "form",
    "location",
    "condition",
    "barcode",
    "acquired_on",
    "price",
    "currency",
    "notes",
    "disposed_on",
]
ENTITLEMENT = [
    "store",
    "account",
    "kind",
    "status",
    "acquired_on",
    "price",
    "currency",
    "source",
    "source_ref",
    "notes",
]

# record type -> (model, exported fields); order matters on import
PERSONAL = {
    "experience": (Experience, EXPERIENCE),
    "opinion": (Opinion, OPINION),
    "progress": (Progress, PROGRESS),
    "possession": (Possession, POSSESSION),
    "entitlement": (Entitlement, ENTITLEMENT),
}
