"""Background job that refreshes automatic relations."""

import logging

from catalog.models import ExternalId, Work
from config.jobs import shared_task
from relations import sources
from relations.models import FranchiseMembership

logger = logging.getLogger(__name__)

BATCH = 50  # works per run, to stay polite to the public APIs


@shared_task(name="Refresh relations")
def refresh_relations():
    """Look up TMDB collections and Wikidata series for works not yet in a franchise."""
    done = 0
    in_franchise = FranchiseMembership.objects.values("work")
    movies = ExternalId.objects.filter(
        namespace="tmdb:movie",
        work__kind="movie",
    ).exclude(work__in=in_franchise)[:BATCH]
    for ext in movies:
        try:
            sources.apply_tmdb_collection(sources.fetch_tmdb_collection(ext.value))
            done += 1
        except Exception:
            logger.exception("TMDB collection lookup failed for %s", ext)
    wikidata = ExternalId.objects.filter(namespace="wikidata:item").exclude(
        work__in=in_franchise
    )[:BATCH]
    for ext in wikidata:
        try:
            work = Work.objects.get(pk=ext.work_id)
            sources.apply_wikidata_series(
                work, sources.fetch_wikidata_series(ext.value)
            )
            done += 1
        except Exception:
            logger.exception("Wikidata lookup failed for %s", ext)
    return done
