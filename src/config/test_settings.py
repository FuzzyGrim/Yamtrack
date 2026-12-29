from decouple import config
from fakeredis import FakeRedisConnection

from . import mock_http
from .settings import *  # noqa: F403

CACHES = {
    "default": {
        "BACKEND": "django_redis.cache.RedisCache",
        "LOCATION": REDIS_URL,  # noqa: F405
        "TIMEOUT": 18000,  # 5 hours
        "OPTIONS": {
            "CONNECTION_POOL_KWARGS": {"connection_class": FakeRedisConnection},
        },
    },
}

CELERY_TASK_ALWAYS_EAGER = True

API_ENABLED = True

TESTING = True

# Steam API key for testing
STEAM_API_KEY = "test_steam_api_key"

# Trakt has no default client ID, and its imports are refused without one
TRAKT_API = "test_trakt_client_id"

# Stored responses are matched by request, so local preferences can't change them
TMDB_NSFW = False
MAL_NSFW = False
MU_NSFW = False
IGDB_NSFW = False
ANILIST_NSFW = False
TMDB_LANG = "en"

# The live tests in app.tests.live check the real providers, everything else runs
# on stored responses
LIVE_PROVIDER_TESTS = config("LIVE_PROVIDER_TESTS", default=False, cast=bool)
if not LIVE_PROVIDER_TESTS:
    mock_http.install()
