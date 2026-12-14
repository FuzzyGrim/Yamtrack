"""Store library importers: parse an export into rows, then record ownership.

A row is a dict with: store, store_id, title and optionally kind, acquired_on,
price, currency. Parsers never touch the database; apply() does.
"""

import csv
import io
import json
from decimal import Decimal, InvalidOperation

from django.conf import settings
from django.db import transaction
from django.utils.dateparse import parse_date

from app.mixins import disable_fetch_releases
from app.models import Game, Item, MediaTypes, Sources
from catalog.models import ExternalId, Kind, Work
from catalog.normalize import normalize_title
from ledger.models import Progress
from ownership.models import Entitlement

KINDS = {k for k, _ in Entitlement.Kind.choices}
# Where an imported game lands. Never Planning: that is for what you intend to play.
LIST_STATUSES = ("Backlog", "Owned", "Wishlist")


def parse_legendary(text):
    """Parse the output of `legendary list --json` (Epic Games Store).

    Each game has app_name and app_title. DLC entries (those with a
    mainGameItem in their metadata) are skipped.
    """
    rows = []
    for game in json.loads(text):
        if (game.get("metadata") or {}).get("mainGameItem"):
            continue
        rows.append(
            {
                "store": "epic",
                "store_id": game["app_name"],
                "title": game["app_title"],
            }
        )
    return rows


def parse_json(text):
    """Parse a JSON list of rows with store, store_id (optional) and title."""
    return [dict(row) for row in json.loads(text)]


def parse_csv(text):
    """Parse CSV with a header row: store, title, and optional extra columns."""
    return list(csv.DictReader(io.StringIO(text)))


PARSERS = {"legendary": parse_legendary, "json": parse_json, "csv": parse_csv}


def register(name, parser):
    """Add a parser from another module without a circular import."""
    PARSERS[name] = parser


def _clean(row, default_status="Backlog"):
    title = (row.get("title") or "").strip()
    store = (row.get("store") or "").strip().lower()
    if not title or not store:
        msg = "Every row needs a store and a title"
        raise ValueError(msg)
    kind = (row.get("kind") or "purchase").strip()
    if kind not in KINDS:
        msg = f"Unknown kind {kind!r}"
        raise ValueError(msg)
    price = (
        (row.get("price") or "").strip()
        if isinstance(row.get("price"), str)
        else row.get("price")
    )
    try:
        price = Decimal(str(price)) if price not in (None, "") else None
    except InvalidOperation as e:
        msg = f"Bad price {price!r}"
        raise ValueError(msg) from e
    acquired = row.get("acquired_on") or None
    status = (row.get("status") or default_status).strip().capitalize()
    if status not in LIST_STATUSES:
        msg = f"Status must be one of {', '.join(LIST_STATUSES)}, not {status!r}"
        raise ValueError(msg)
    return {
        "status": status,
        "store": store,
        "store_id": str(row.get("store_id") or "").strip(),
        "title": title,
        "kind": kind,
        "acquired_on": parse_date(acquired[:10]) if acquired else None,
        "price": price,
        "currency": (row.get("currency") or "").strip().upper()[:3],
    }


def _work_for(row, index):
    """Find the game this row is, or create it. Returns (work, created).

    index maps normalised title -> work for every game and is kept up to date.
    """
    namespace = f"{row['store']}:game"
    if row["store_id"]:
        found = (
            ExternalId.objects.filter(namespace=namespace, value=row["store_id"])
            .select_related("work")
            .first()
        )
        if found:
            return found.work, False
    key = normalize_title(row["title"])
    work = index.get(key)
    created = work is None
    if created:
        work = Work.objects.create(kind=Kind.GAME, title=row["title"])
        index[key] = work
    if row["store_id"]:
        ExternalId.objects.get_or_create(
            namespace=namespace, value=row["store_id"], defaults={"work": work}
        )
    return work, created


def _track(user, work, status):
    """Put the game on the user's game list with this status, unless already there.

    The classic game list is what people look at, so an import that only wrote
    ownership would be invisible. An existing entry keeps whatever status it has.
    """
    item = work.item
    with disable_fetch_releases():  # manual games have no releases to look up
        if item is None:
            item = Item.objects.create(
                media_id=Item.generate_manual_id(),
                source=Sources.MANUAL.value,
                media_type=MediaTypes.GAME.value,
                title=work.title,
                image=settings.IMG_NONE,
            )
            work.item = item
            work.save(update_fields=["item"])
        _, made = Game.objects.get_or_create(
            item=item, user=user, defaults={"status": status}
        )
    if made:
        Progress.objects.update_or_create(
            user=user, work=work, mode="default", defaults={"status": status}
        )
    return made


def apply(user, rows, source, default_status="Backlog"):
    """Record ownership and list entries for rows. All or nothing; safe to repeat.

    Owned games land on the list as default_status (Backlog, or Owned for "owned,
    not planned"), wishlist rows as Wishlist; none is ever Planning.
    Returns counts: rows, new_entitlements, new_works, new_listed.
    Raises ValueError on a bad row.
    """
    counts = {"rows": 0, "new_entitlements": 0, "new_works": 0, "new_listed": 0}
    with transaction.atomic():
        index = {
            normalize_title(w.title): w for w in Work.objects.filter(kind=Kind.GAME)
        }
        for raw in rows:
            row = _clean(raw, default_status)
            work, created = _work_for(row, index)
            counts["rows"] += 1
            counts["new_works"] += created
            counts["new_listed"] += _track(user, work, row["status"])
            if row["status"] == "Wishlist":
                continue
            ref = row["store_id"] or normalize_title(row["title"])
            _, new = Entitlement.objects.update_or_create(
                user=user,
                source=source,
                source_ref=f"{row['store']}:{ref}",
                defaults={
                    "work": work,
                    "store": row["store"],
                    "kind": row["kind"],
                    "acquired_on": row["acquired_on"],
                    "price": row["price"],
                    "currency": row["currency"],
                },
            )
            counts["new_entitlements"] += new
    return counts
