"""Exports in the file formats other services import."""

import csv
import io
from itertools import groupby
from xml.etree import ElementTree as ET

from django.utils import timezone

from app.models import TV, Anime, Book, Episode, Manga, Movie, Sources, Status

MAL_STATUS = {
    Status.COMPLETED: "Completed",
    Status.RETIRED: "Completed",
    Status.IN_PROGRESS: "Watching",
    Status.ENDLESS: "Watching",
    Status.ACTIVE: "Watching",
    Status.PAUSED: "On-Hold",
    Status.LAPSED: "On-Hold",
    Status.DROPPED: "Dropped",
    Status.PLANNING: "Plan to Watch",
    Status.BACKLOG: "Plan to Watch",
    Status.WISHLIST: "Plan to Watch",
}


def _day(moment, empty=""):
    return timezone.localtime(moment).date().isoformat() if moment else empty


def letterboxd_csv(user):
    """Return the finished movie watches as a Letterboxd import CSV."""
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(["tmdbID", "Title", "Rating10", "WatchedDate", "Rewatch", "Review"])
    watches = (
        Movie.objects.filter(user=user, status=Status.COMPLETED)
        .select_related("item")
        .order_by("item_id", "end_date", "created_at")
    )
    for _, group in groupby(watches, key=lambda m: m.item_id):
        for number, movie in enumerate(group):
            item = movie.item
            writer.writerow(
                [
                    item.media_id if item.source == Sources.TMDB else "",
                    item.title,
                    # Letterboxd's Rating10 is a whole number from 1
                    max(1, round(movie.score)) if movie.score is not None else "",
                    _day(movie.end_date),
                    "Yes" if number else "",
                    movie.notes,
                ]
            )
    return out.getvalue()


def mal_xml(user, kind):
    """Return the MyAnimeList list XML for "anime" or "manga" (AniList reads it too).

    Only entries tracked against MyAnimeList ids can be matched there.
    """
    anime = kind == "anime"
    model = Anime if anime else Manga
    root = ET.Element("myanimelist")

    def add(parent, tag, value):
        ET.SubElement(parent, tag).text = str(value)

    add(ET.SubElement(root, "myinfo"), "user_export_type", 1 if anime else 2)
    entries = (
        model.objects.filter(
            user=user, item__source=Sources.MAL, status__in=list(MAL_STATUS)
        )
        .select_related("item")
        .order_by("item_id", "created_at")
    )
    for _, group in groupby(entries, key=lambda m: m.item_id):
        rows = list(group)
        latest = rows[-1]
        status = MAL_STATUS[latest.status]
        if not anime:
            status = status.replace("Watch", "Read")
        repeats = sum(row.status == Status.COMPLETED for row in rows[:-1])
        node = ET.SubElement(root, kind)
        add(
            node,
            "series_animedb_id" if anime else "manga_mangadb_id",
            latest.item.media_id,
        )
        add(
            node,
            "my_watched_episodes" if anime else "my_read_chapters",
            latest.progress,
        )
        add(node, "my_start_date", _day(latest.start_date, "0000-00-00"))
        add(node, "my_finish_date", _day(latest.end_date, "0000-00-00"))
        add(node, "my_score", round(latest.score or 0))
        add(node, "my_status", status)
        add(node, "my_times_watched" if anime else "my_times_read", repeats)
        add(node, "my_comments", latest.notes)
        add(node, "update_on_import", 1)
    return ET.tostring(root, encoding="unicode", xml_declaration=True)


def _last_episodes(user):
    """Return {(source, media_id): "S01E02"} of the furthest watched episode."""
    rows = (
        Episode.objects.filter(related_season__user=user, item__season_number__gt=0)
        .order_by("item__season_number", "item__episode_number")
        .values_list(
            "item__source",
            "item__media_id",
            "item__season_number",
            "item__episode_number",
        )
    )
    return {(source, mid): f"S{s:02}E{e:02}" for source, mid, s, e in rows}


def simkl_csv(user):
    """Return films, shows and anime as a Simkl import CSV.

    Columns and values as documented on https://simkl.com/apps/import/csv/
    """
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(
        [
            "Type",
            "TMDB_ID",
            "MAL_ID",
            "Title",
            "LastEpWatched",
            "Watchlist",
            "WatchedDate",
            "Rating",
            "Memo",
        ]
    )
    last = _last_episodes(user)
    for kind, model in (("movie", Movie), ("tv", TV), ("anime", Anime)):
        entries = (
            model.objects.filter(user=user)
            .select_related("item")
            .order_by("item_id", "created_at")
        )
        for _, group in groupby(entries, key=lambda m: m.item_id):
            entry = list(group)[-1]
            item = entry.item
            episode, day = "", None
            if kind == "tv":
                # a show's dates are computed per episode; the column is optional
                episode = last.get((item.source, item.media_id), "")
            else:
                day = entry.end_date
                if kind == "anime" and entry.progress:
                    episode = f"S01E{entry.progress:02}"
            status = MAL_STATUS.get(entry.status, "Plan to Watch")
            writer.writerow(
                [
                    kind,
                    item.media_id if item.source == Sources.TMDB else "",
                    item.media_id if item.source == Sources.MAL else "",
                    item.title,
                    episode,
                    status.lower().replace("-", " "),
                    timezone.localtime(day).strftime("%d-%m-%Y") if day else "",
                    max(1, round(entry.score)) if entry.score is not None else "",
                    entry.notes,
                ]
            )
    return out.getvalue()


GOODREADS_SHELF = {
    Status.COMPLETED: "read",
    Status.IN_PROGRESS: "currently-reading",
    Status.PLANNING: "to-read",
    Status.BACKLOG: "to-read",
    Status.WISHLIST: "to-read",
}


def goodreads_csv(user):
    """Return the books as a Goodreads import CSV."""
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(
        ["Title", "Author", "ISBN", "My Rating", "Date Read", "Exclusive Shelf"]
    )
    books = (
        Book.objects.filter(user=user)
        .select_related("item", "item__work__book")
        .order_by("item__title", "created_at")
    )
    for book in books:
        work = getattr(book.item, "work", None)
        detail = getattr(work, "book", None)
        writer.writerow(
            [
                book.item.title,
                detail.authors if detail else "",
                detail.isbn if detail else "",
                # stored 0 to 10, Goodreads takes whole stars with 0 for none
                max(1, round(book.score / 2)) if book.score is not None else 0,
                _day(book.end_date),
                GOODREADS_SHELF.get(book.status, ""),
            ]
        )
    return out.getvalue()
