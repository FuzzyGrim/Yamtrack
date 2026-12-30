import logging
import time

import requests
from defusedxml import ElementTree
from django.conf import settings
from django.utils.translation import gettext as _
from pyrate_limiter import RedisBucket
from redis import Redis
from requests.adapters import HTTPAdapter
from requests_ratelimiter import LimiterAdapter, LimiterSession

from app.models import MediaTypes, Sources
from app.providers import (
    anilist,
    bgg,
    comicvine,
    hardcover,
    igdb,
    mal,
    mangaupdates,
    manual,
    openlibrary,
    tmdb,
)

logger = logging.getLogger(__name__)

# Longest Retry-After the request is retried for; longer waits fail fast.
MAX_RATE_LIMIT_WAIT = 60


def get_redis_client():
    """Return a Redis client."""
    if settings.TESTING:
        import fakeredis  # noqa: PLC0415

        return fakeredis.FakeRedis()
    return Redis.from_url(settings.REDIS_URL)


redis_db = get_redis_client()
bucket_key = f"{settings.REDIS_PREFIX}_api" if settings.REDIS_PREFIX else "api"

session = LimiterSession(
    per_second=5,
    bucket_class=RedisBucket,
    bucket_kwargs={"redis": redis_db, "bucket_key": bucket_key},
)

session.mount("http://", HTTPAdapter(max_retries=3))
session.mount("https://", HTTPAdapter(max_retries=3))

session.mount(
    "https://api.myanimelist.net/v2",
    LimiterAdapter(per_minute=30),
)
session.mount(
    "https://graphql.anilist.co",
    LimiterAdapter(per_minute=28),
)
session.mount(
    "https://api.igdb.com/v4",
    LimiterAdapter(per_second=3),
)
session.mount(
    "https://api.tvmaze.com",
    LimiterAdapter(per_second=2),
)
session.mount(
    "https://comicvine.gamespot.com/api",
    LimiterAdapter(per_hour=190),
)
session.mount(
    "https://openlibrary.org",
    LimiterAdapter(per_minute=20),
)
# Hardcover allows 60 requests per minute but only bursts of 10, so pace the
# requests evenly instead of allowing a burst of the whole minute's quota
session.mount(
    "https://api.hardcover.app/v1/graphql",
    LimiterAdapter(per_second=1),
)
session.mount(
    "https://boardgamegeek.com/xmlapi2",
    LimiterAdapter(per_second=2),
)
session.mount(
    "https://www.omdbapi.com",
    LimiterAdapter(per_second=2),
)
session.mount(
    "https://www.rottentomatoes.com",
    LimiterAdapter(per_second=1),
)


class ProviderAPIError(Exception):
    """Exception raised when a provider API fails to respond."""

    def __init__(self, provider, error, details=None):
        """Initialize the exception with the provider name."""
        self.provider = provider
        response = getattr(error, "response", None)
        self.status_code = getattr(response, "status_code", None)
        try:
            provider_label = Sources(provider).label
        except ValueError:
            provider_label = provider.title()

        error_text = getattr(response, "text", str(error))
        logger.error("%s error: %s", provider_label, error_text)

        message_params = {
            "provider": provider_label,
            "status_code": self.status_code,
            "details": details,
        }
        if self.status_code is None and details:
            message = _(
                "There was an error contacting the %(provider)s API "
                "(network error): %(details)s. Check the logs for more details.",
            )
        elif self.status_code is None:
            message = _(
                "There was an error contacting the %(provider)s API "
                "(network error). Check the logs for more details.",
            )
        elif details:
            message = _(
                "There was an error contacting the %(provider)s API "
                "(HTTP %(status_code)s): %(details)s. "
                "Check the logs for more details.",
            )
        else:
            message = _(
                "There was an error contacting the %(provider)s API "
                "(HTTP %(status_code)s). Check the logs for more details.",
            )
        super().__init__(message % message_params)


def raise_not_found_error(provider, media_id, media_type="item"):
    """
    Raise a 404 ProviderAPIError for when a media item is not found.

    Args:
        provider: The provider source value (e.g., Sources.COMICVINE.value)
        media_id: The media ID that was not found
        media_type: The type of media (e.g., "comic", "game", "book")
    """
    error_msg = f"{media_type.capitalize()} with ID {media_id} not found"
    logger.error("%s: %s", provider, error_msg)

    # Create a mock 404 error response
    mock_response = type(
        "obj",
        (object,),
        {
            "status_code": 404,
            "text": error_msg,
        },
    )()
    mock_error = requests.exceptions.HTTPError(response=mock_response)

    details = _("No result found with ID %(media_id)s") % {"media_id": media_id}
    raise ProviderAPIError(provider, mock_error, details)


def api_request(
    provider,
    method,
    url,
    *,
    params=None,
    data=None,
    headers=None,
    response_format="json",
):
    """Make a request to the API and return the response.

    Args:
        provider: Provider identifier for error messages
        method: HTTP method ("GET" or "POST")
        url: Request URL
        params: Query params for GET, JSON body for POST
        data: Raw data for POST
        headers: Request headers
        response_format: "json" (default), "xml" for XML parsing or "text" for raw HTML

    Returns:
        Parsed JSON dict, ElementTree for XML or str for text

    Raises:
        requests.exceptions.HTTPError: The provider responded with an error
        ProviderAPIError: The provider couldn't be reached or didn't respond
    """
    try:
        request_kwargs = {
            "url": url,
            "headers": headers,
            "timeout": settings.REQUEST_TIMEOUT,
        }

        if method == "GET":
            request_kwargs["params"] = params
            request_func = session.get
        elif method == "POST":
            request_kwargs["data"] = data
            request_kwargs["json"] = params
            request_func = session.post

        response = request_func(**request_kwargs)
        response.raise_for_status()

        if response_format == "xml":
            return ElementTree.fromstring(response.text)
        if response_format == "text":
            return response.text
        return response.json()

    except requests.exceptions.HTTPError as error:
        error_resp = error.response
        status_code = error_resp.status_code

        # handle rate limiting
        if status_code == requests.codes.too_many_requests:
            seconds_to_wait = _retry_after_seconds(error_resp)
            if seconds_to_wait > MAX_RATE_LIMIT_WAIT:
                # Sleeping here blocks the web worker, so a long quota reset
                # (e.g. a daily limit) would hang the page until the proxy
                # times out. Fail now and let the caller report the error.
                logger.warning(
                    "Rate limited for %s seconds, longer than %s; not retrying",
                    seconds_to_wait,
                    MAX_RATE_LIMIT_WAIT,
                )
                raise error from None
            logger.warning("Rate limited, waiting %s seconds", seconds_to_wait)
            time.sleep(seconds_to_wait + 3)
            logger.info("Retrying request")
            return api_request(
                provider,
                method,
                url,
                params=params,
                data=data,
                headers=headers,
                response_format=response_format,
            )

        raise error from None

    except (
        requests.exceptions.ConnectionError,
        requests.exceptions.Timeout,
    ) as error:
        # without a response there is nothing for the provider to handle, so
        # raise the error callers already expect from a failing provider
        raise ProviderAPIError(provider, error) from error


def _retry_after_seconds(response):
    """Return the Retry-After delay of a 429 response, defaulting to 5 seconds."""
    try:
        return max(0, int(response.headers.get("Retry-After", 5)))
    except (TypeError, ValueError):
        # Retry-After can also be an HTTP date; fall back to the default.
        return 5


def get_media_metadata(
    media_type,
    media_id,
    source,
    season_numbers=None,
    episode_number=None,
):
    """Return the metadata for the selected media."""
    if source == Sources.MANUAL.value:
        if media_type == MediaTypes.SEASON.value:
            return manual.season(media_id, season_numbers[0])
        if media_type == MediaTypes.EPISODE.value:
            return manual.episode(media_id, season_numbers[0], episode_number)
        if media_type == "tv_with_seasons":
            media_type = MediaTypes.TV.value
        return manual.metadata(media_id, media_type)

    metadata_retrievers = {
        MediaTypes.ANIME.value: lambda: (
            anilist.anime(media_id)
            if source == Sources.ANILIST.value
            else mal.anime(media_id)
        ),
        MediaTypes.MANGA.value: lambda: {
            Sources.MANGAUPDATES.value: mangaupdates.manga,
            Sources.ANILIST.value: anilist.manga,
        }.get(source, mal.manga)(media_id),
        MediaTypes.TV.value: lambda: tmdb.tv(media_id),
        "tv_with_seasons": lambda: tmdb.tv_with_seasons(media_id, season_numbers),
        MediaTypes.SEASON.value: lambda: tmdb.tv_with_seasons(media_id, season_numbers)[
            f"season/{season_numbers[0]}"
        ],
        MediaTypes.EPISODE.value: lambda: tmdb.episode(
            media_id,
            season_numbers[0],
            episode_number,
        ),
        MediaTypes.MOVIE.value: lambda: tmdb.movie(media_id),
        MediaTypes.GAME.value: lambda: igdb.game(media_id),
        MediaTypes.BOOK.value: lambda: (
            hardcover.book(media_id)
            if source == Sources.HARDCOVER.value
            else openlibrary.book(media_id)
        ),
        MediaTypes.COMIC.value: lambda: comicvine.comic(media_id),
        MediaTypes.BOARDGAME.value: lambda: bgg.boardgame(media_id),
    }
    return metadata_retrievers[media_type]()


def search(  # noqa: PLR0913
    media_type,
    query,
    page,
    source=None,
    *,
    limit=None,
    offset=None,
    user=None,
    show_adult_titles=True,
):
    """Search for media based on the query and return the results."""
    if source == Sources.MANUAL.value:
        return manual.search(
            media_type,
            query,
            page=page,
            limit=limit,
            offset=offset,
            user=user,
        )

    search_handlers = {
        MediaTypes.MANGA.value: lambda: (
            mangaupdates.search(query, page, show_adult_titles=show_adult_titles)
            if source == Sources.MANGAUPDATES.value
            else anilist.search(
                media_type, query, page, show_adult_titles=show_adult_titles
            )
            if source == Sources.ANILIST.value
            else mal.search(
                media_type, query, page, show_adult_titles=show_adult_titles
            )
        ),
        MediaTypes.ANIME.value: lambda: (
            anilist.search(media_type, query, page, show_adult_titles=show_adult_titles)
            if source == Sources.ANILIST.value
            else mal.search(
                media_type, query, page, show_adult_titles=show_adult_titles
            )
        ),
        MediaTypes.TV.value: lambda: tmdb.search(
            media_type, query, page, show_adult_titles=show_adult_titles
        ),
        MediaTypes.MOVIE.value: lambda: tmdb.search(
            media_type, query, page, show_adult_titles=show_adult_titles
        ),
        MediaTypes.SEASON.value: lambda: tmdb.search(
            MediaTypes.TV.value, query, page, show_adult_titles=show_adult_titles
        ),
        MediaTypes.EPISODE.value: lambda: tmdb.search(
            MediaTypes.TV.value, query, page, show_adult_titles=show_adult_titles
        ),
        MediaTypes.GAME.value: lambda: igdb.search(
            query, page, show_adult_titles=show_adult_titles
        ),
        MediaTypes.BOOK.value: lambda: (
            openlibrary.search(query, page)
            if source == Sources.OPENLIBRARY.value
            else hardcover.search(query, page)
        ),
        MediaTypes.COMIC.value: lambda: comicvine.search(query, page),
        MediaTypes.BOARDGAME.value: lambda: bgg.search(query, page),
    }
    return search_handlers[media_type]()
