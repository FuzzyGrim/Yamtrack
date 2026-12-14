"""Background job that builds franchises automatically."""

import logging
import time

from catalog.models import ExternalId, Work
from config.jobs import shared_task
from relations import nesting, series, sources
from relations.models import FranchiseMembership, RelationCheck

logger = logging.getLogger(__name__)

BATCH = 50  # works per round, to stay polite to the public APIs
BUDGET = 240  # seconds per run; the next run carries on


def _pending(namespace, source):
    done = RelationCheck.objects.filter(source=source).values("work")
    # Sitting in a series (a TMDB collection) must not stop the franchise lookup.
    in_franchise = FranchiseMembership.objects.filter(
        franchise__kind="franchise"
    ).values("work")
    return (
        ExternalId.objects.filter(namespace=namespace)
        .exclude(work__in=in_franchise)
        .exclude(work__in=done)
    )


def _look_up(ext, source, handler):
    try:
        handler(ext)
        ok = True
    except Exception:
        logger.exception("%s lookup failed for %s", source, ext)
        ok = False
    if ok:  # a failed lookup is retried next run
        RelationCheck.objects.update_or_create(work_id=ext.work_id, source=source)
    return ok


def _tmdb(ext):
    sources.apply_tmdb_collection(sources.fetch_tmdb_collection(ext.value))


def _wikidata(ext):
    work = Work.objects.get(pk=ext.work_id)
    sources.apply_wikidata_series(work, sources.fetch_wikidata_series(ext.value))


def _via_wikidata(prop):
    """Find the work's Wikidata item from its TMDB id, then its franchise."""

    def handler(ext):
        qid = sources.fetch_wikidata_qid(prop, ext.value)
        if qid:
            work = Work.objects.get(pk=ext.work_id)
            sources.apply_wikidata_series(work, sources.fetch_wikidata_series(qid))

    return handler


@shared_task(name="Refresh relations")
def refresh_relations():
    """Drain every work not yet checked against TMDB collections and Wikidata.

    Each work is asked once per source and remembered, so the whole library is
    covered over a few runs instead of the same 50 titles every hour. Title
    series (games, books, comics) need no network and run every time.
    """
    done = 0
    deadline = time.monotonic() + BUDGET
    for namespace, source, handler in (
        ("tmdb:movie", "tmdb_collection", _tmdb),
        ("wikidata:item", "wikidata_series", _wikidata),
        ("tmdb:movie", "wikidata_tmdb_movie", _via_wikidata("P4947")),
        ("tmdb:tv", "wikidata_tmdb_tv", _via_wikidata("P4983")),
    ):
        while time.monotonic() < deadline:
            batch = list(_pending(namespace, source)[:BATCH])
            if not batch:
                break
            done += sum(_look_up(ext, source, handler) for ext in batch)
    made = series.apply_title_series()
    nesting.nest_series()
    return done + made
