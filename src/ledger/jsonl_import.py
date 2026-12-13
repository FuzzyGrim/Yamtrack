"""Import a user export. Safe to repeat: every record is matched before created."""

import json
from decimal import Decimal

from django.db import DatabaseError, transaction
from django.utils.dateparse import parse_date, parse_datetime

from catalog.models import Edition, ExternalId, Part, Work
from ledger.spec import DATES, DATETIMES, DECIMALS, PERSONAL, SCHEMA
from relations.models import Franchise, FranchiseMembership, Relation


def convert(field, value):
    """Turn a JSON value back into the Python type of its model field."""
    empty = value in (None, "")
    if field in DATES:
        return None if empty else parse_date(value[:10])
    if field in DATETIMES:
        return None if empty else parse_datetime(value)
    if field in DECIMALS:
        return None if empty else Decimal(value)
    return value


class Importer:
    """Holds the id maps of one import run."""

    def __init__(self, user):
        """Start an empty run for a user."""
        self.user = user
        self.counts = {}
        self.works, self.editions, self.parts, self.exps = {}, {}, {}, {}

    def bump(self, name, *, created):
        """Count a created row."""
        if created:
            self.counts[name] = self.counts.get(name, 0) + 1

    def subject(self, rec):
        """Resolve the subject of a personal record."""
        if rec.get("part"):
            return {"part": self.parts[rec["part"]]}
        if rec.get("edition"):
            return {"edition": self.editions[rec["edition"]]}
        return {"work": self.works[rec["work"]]}

    def catalog(self, records):
        """Create or match works, ids, editions and parts."""
        for rec in records:
            if rec["type"] == "external_id" and rec["work"] not in self.works:
                found = ExternalId.objects.filter(
                    namespace=rec["namespace"], value=rec["value"]
                ).first()
                if found:
                    self.works[rec["work"]] = found.work
        for rec in records:
            self._catalog_record(rec)

    def _catalog_record(self, rec):
        kind = rec["type"]
        if kind == "work" and rec["id"] not in self.works:
            self.works[rec["id"]] = Work.objects.create(
                kind=rec["kind"],
                title=rec["title"],
                original_title=rec["original_title"],
                first_release_date=convert("acquired_on", rec["first_release_date"]),
                facets=rec["facets"],
                image=rec["image"],
            )
            self.bump("work", created=True)
        elif kind == "external_id":
            _, c = ExternalId.objects.get_or_create(
                namespace=rec["namespace"],
                value=rec["value"],
                defaults={"work": self.works[rec["work"]]},
            )
            self.bump("external_id", created=c)
        elif kind == "edition":
            obj, c = Edition.objects.get_or_create(
                work=self.works[rec["work"]],
                number=rec["number"],
                defaults={
                    "title": rec["title"],
                    "release_date": convert("acquired_on", rec["release_date"]),
                },
            )
            self.editions[rec["id"]] = obj
            self.bump("edition", created=c)
        elif kind == "part":
            obj, c = Part.objects.get_or_create(
                work=self.works[rec["work"]],
                edition=self.editions.get(rec["edition"]),
                number=rec["number"],
                defaults={"title": rec["title"]},
            )
            self.parts[rec["id"]] = obj
            self.bump("part", created=c)

    def personal(self, name, records):
        """Create the personal rows of one type."""
        model, fields = PERSONAL[name]
        for rec in records:
            if rec["type"] != name:
                continue
            values = {f: convert(f, rec[f]) for f in fields if f != "experience"}
            sub = self.subject(rec)
            handler = getattr(self, f"_{name}")
            obj, created = handler(model, values, sub, rec)
            if name == "experience":
                self.exps[rec["id"]] = obj
            self.bump(name, created=created)

    def _experience(self, model, values, sub, rec):
        if rec["source_ref"]:
            return model.objects.get_or_create(
                user=self.user,
                source=rec["source"],
                source_ref=rec["source_ref"],
                defaults={**values, **sub},
            )
        keys = ("source", "started_at", "ended_at", "amount")
        found = model.objects.filter(
            user=self.user, source_ref="", **{k: values[k] for k in keys}, **sub
        ).first()
        if found:
            return found, False
        return model.objects.create(user=self.user, **values, **sub), True

    def _opinion(self, model, values, sub, rec):
        exp = self.exps.get(rec["experience"])
        if exp is None:
            return model.objects.update_or_create(
                user=self.user, experience=None, **sub, defaults=values
            )
        return model.objects.get_or_create(
            user=self.user, experience=exp, **sub, defaults=values
        )

    def _progress(self, model, values, sub, rec):  # noqa: ARG002
        mode = values.pop("mode")
        return model.objects.update_or_create(
            user=self.user, mode=mode, **sub, defaults=values
        )

    def _owned(self, model, values, sub, ident_keys):
        if values.get("source_ref"):
            ident_keys = ("source", "source_ref")
        ident = {k: values[k] for k in ident_keys}
        rest = {k: v for k, v in values.items() if k not in ident}
        return model.objects.get_or_create(
            user=self.user, **sub, **ident, defaults=rest
        )

    def _possession(self, model, values, sub, rec):  # noqa: ARG002
        return self._owned(model, values, sub, ("form", "location", "barcode"))

    def _entitlement(self, model, values, sub, rec):  # noqa: ARG002
        return self._owned(model, values, sub, ("store", "kind"))

    def graph(self, records):
        """Create relations and franchise memberships."""
        for rec in records:
            if rec["type"] == "relation":
                _, c = Relation.objects.get_or_create(
                    from_work=self.works[rec["from"]],
                    to_work=self.works[rec["to"]],
                    type=rec["relation"],
                    defaults={
                        k: rec[k] for k in ("source", "confidence", "status", "canon")
                    },
                )
                self.bump("relation", created=c)
            elif rec["type"] == "membership":
                franchise = self._franchise(rec)
                _, c = FranchiseMembership.objects.get_or_create(
                    franchise=franchise,
                    work=self.works[rec["work"]],
                    defaults={"source": rec["source"]},
                )
                self.bump("membership", created=c)

    @staticmethod
    def _franchise(rec):
        qid = rec["wikidata_qid"]
        found = Franchise.objects.filter(wikidata_qid=qid).first() if qid else None
        return (
            found
            or Franchise.objects.get_or_create(
                name=rec["franchise"], defaults={"wikidata_qid": qid}
            )[0]
        )


def import_jsonl(user, lines):
    """Load JSON lines made by export_jsonl for a user. Returns created counts.

    Malformed input of any kind raises ValueError and changes nothing.
    """
    try:
        records = [json.loads(line) for line in lines if line.strip()]
        for rec in records:
            if rec["type"] == "header" and rec.get("schema") != SCHEMA:
                msg = f"Unsupported export schema {rec.get('schema')}"
                raise ValueError(msg)  # noqa: TRY301
        run = Importer(user)
        with transaction.atomic():  # all or nothing
            run.catalog(records)
            for name in PERSONAL:
                run.personal(name, records)
            run.graph(records)
    except ValueError:
        raise
    except (KeyError, TypeError, AttributeError, ArithmeticError, DatabaseError) as e:
        msg = f"Malformed export: {type(e).__name__}"
        raise ValueError(msg) from e
    return run.counts
