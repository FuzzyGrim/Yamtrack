"""Store library importers: parse an export into rows, then record ownership.

A row is a dict with: store, store_id, title and optionally kind, acquired_on,
price, currency. Parsers never touch the database; apply() does.
"""

import csv
import io
import json
from decimal import Decimal, InvalidOperation

from django.db import transaction
from django.utils.dateparse import parse_date

from catalog.models import ExternalId, Kind, Work
from catalog.normalize import normalize_title
from ownership.models import Entitlement

KINDS = {k for k, _ in Entitlement.Kind.choices}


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


def _clean(row):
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
    return {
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


def apply(user, rows, source):
    """Record ownership for rows. All or nothing; safe to repeat.

    Returns counts: rows, new_entitlements, new_works. Raises ValueError on a bad row.
    """
    counts = {"rows": 0, "new_entitlements": 0, "new_works": 0}
    with transaction.atomic():
        index = {
            normalize_title(w.title): w for w in Work.objects.filter(kind=Kind.GAME)
        }
        for raw in rows:
            row = _clean(raw)
            work, created = _work_for(row, index)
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
            counts["rows"] += 1
            counts["new_entitlements"] += new
            counts["new_works"] += created
    return counts
