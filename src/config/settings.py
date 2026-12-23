"""Django settings for the MediaLedger project."""

import json
import sys
import warnings
import zoneinfo
from pathlib import Path
from urllib.parse import urljoin, urlparse

from celery.schedules import crontab
from decouple import (
    Config,
    Csv,
    RepositorySecret,
    Undefined,
    UndefinedValueError,
    config,
    undefined,
)
from django.core.cache import CacheKeyWarning
from django.core.exceptions import ImproperlyConfigured

BASE_URL = config("BASE_URL", default=None)
if BASE_URL:
    FORCE_SCRIPT_NAME = BASE_URL

REDIS_PREFIX = config("REDIS_PREFIX", default=None)

# Build paths inside the project like this: BASE_DIR / 'subdir'.
BASE_DIR = Path(__file__).resolve().parent.parent


def secret(key, default=undefined, **kwargs):
    """Try to read a config value from a secret file.

    If only the filename is given, try to read from /run/secrets/<key>.
    If an absolute path is specified, try to read from this path.
    """
    has_default = not isinstance(default, Undefined)
    file_default = default if has_default else None

    file = config(key, file_default, **kwargs)

    if file is None:
        return default if has_default else undefined
    if file == file_default:
        return file_default

    path = Path(file)
    try:
        if path.is_absolute():
            secret_value = Config(RepositorySecret(path.parent))(
                path.stem,
                default,
                **kwargs,
            )
        else:
            secret_value = Config(RepositorySecret())(file, default, **kwargs)
    except (
        FileNotFoundError,
        IsADirectoryError,
        UndefinedValueError,
    ) as err:
        msg = f"File from {key} not found. Please check the path and filename."
        raise UndefinedValueError(msg) from err
    else:
        if isinstance(secret_value, str):
            return secret_value.strip()
        return secret_value


# Quick-start development settings - unsuitable for production
# See https://docs.djangoproject.com/en/stable/howto/deployment/checklist/

# SECURITY WARNING: keep the secret key used in production secret!
SECRET_KEY = config(
    "SECRET",
    default=secret("SECRET_FILE", default="ifx7bdUWo5EwC2NQNihjRjOrW00Cdv5Y"),
)


# SECURITY WARNING: don't run with debug turned on in production!
DEBUG = config("DEBUG", default=False, cast=bool)

INTERNAL_IPS = ["127.0.0.1"]

ALLOWED_HOSTS = config("ALLOWED_HOSTS", default="*", cast=Csv())

if ALLOWED_HOSTS != ["*"]:
    if "localhost" not in ALLOWED_HOSTS:
        ALLOWED_HOSTS.append("localhost")
    if "127.0.0.1" not in ALLOWED_HOSTS:
        ALLOWED_HOSTS.append("127.0.0.1")


CSRF_TRUSTED_ORIGINS = config("CSRF", default="", cast=Csv())

URLS = config("URLS", default="", cast=Csv())

for url in URLS:
    CSRF_TRUSTED_ORIGINS.append(url)
    ALLOWED_HOSTS.append(urlparse(url).hostname)

if BASE_URL:
    CSRF_COOKIE_PATH = BASE_URL + "/"

SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
X_FRAME_OPTIONS = "SAMEORIGIN"
# Set to the max-age in seconds to send HSTS, only when every address is https.
SECURE_HSTS_SECONDS = config("ML_HSTS_SECONDS", default=0, cast=int)

# Application definition

INSTALLED_APPS = [
    "django.contrib.auth",
    "django.contrib.admin",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "api",
    "app",
    "catalog",
    "events",
    "ledger",
    "social",
    "sports",
    "plugins",
    "listens",
    "ownership",
    "relations",
    "gameplay",
    "integrations",
    "lists",
    "apikeys",
    "webapi",
    "users",
    "debug_toolbar",
    "django_celery_beat",
    "django_celery_results",
    "django_select2",
    "simple_history",
    "widget_tweaks",
    "health_check",
    "allauth",
    "allauth.account",
    "allauth.socialaccount",
    "django.contrib.humanize",
    "rest_framework",
    "drf_spectacular",
]

REST_FRAMEWORK = {
    "DEFAULT_PERMISSION_CLASSES": [
        "rest_framework.permissions.IsAuthenticated",
        "api.permissions.HasScope",
    ],
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "api.authentication.ScopedTokenAuthentication",
    ],
    "DEFAULT_SCHEMA_CLASS": "api.schemas.ApiAutoSchema",
    "DEFAULT_RENDERER_CLASSES": ("rest_framework.renderers.JSONRenderer",),
    "EXCEPTION_HANDLER": "api.exceptions.api_exception_handler",
}

APPEND_SLASH = True

MIDDLEWARE = [
    "debug_toolbar.middleware.DebugToolbarMiddleware",
    "django.middleware.security.SecurityMiddleware",
    "app.middleware.SecurityHeadersMiddleware",
    "app.posters.PosterCacheMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.locale.LocaleMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "app.middleware.UserLanguageMiddleware",
    "integrations.provider_keys.ProviderKeysMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "django.contrib.auth.middleware.LoginRequiredMiddleware",
    "simple_history.middleware.HistoryRequestMiddleware",
    "allauth.account.middleware.AccountMiddleware",
    "app.middleware.ProviderAPIErrorMiddleware",
    "app.middleware.BadInputMiddleware",
    # Convert HTML 404s for API requests into JSON responses
    "api.middleware.ApiJsonErrorMiddleware",
]

YAMTRACK_AUTO_LOGIN_USERNAME = config("YAMTRACK_AUTO_LOGIN_USERNAME", default=None)
if YAMTRACK_AUTO_LOGIN_USERNAME:
    _index = MIDDLEWARE.index("django.contrib.auth.middleware.AuthenticationMiddleware")
    # This allows auto-login if the user is not already authenticated.
    MIDDLEWARE.insert(_index + 1, "app.middleware.AutoLoginMiddleware")

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
                "django.template.context_processors.i18n",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "django.template.context_processors.media",
                "app.context_processors.export_vars",
                "app.context_processors.media_enums",
                "app.context_processors.persistent_messages",
            ],
        },
    },
]

AUTHENTICATION_BACKENDS = [
    "django.contrib.auth.backends.ModelBackend",
    "allauth.account.auth_backends.AuthenticationBackend",
]

WSGI_APPLICATION = "config.wsgi.application"

# Database
# https://docs.djangoproject.com/en/stable/ref/settings/#databases

# create db folder if it doesn't exist
Path(BASE_DIR / "db").mkdir(parents=True, exist_ok=True)

if config("DB_HOST", default=None):
    DB_POOL_MIN_SIZE = config("DB_POOL_MIN_SIZE", default=1, cast=int)
    DB_POOL_MAX_SIZE = config("DB_POOL_MAX_SIZE", default=4, cast=int)

    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.postgresql",
            "HOST": config("DB_HOST"),
            "NAME": config("DB_NAME", default=secret("DB_NAME_FILE")),
            "USER": config("DB_USER", default=secret("DB_USER_FILE", default=None)),
            "PASSWORD": config(
                "DB_PASSWORD",
                default=secret("DB_PASSWORD_FILE", default=None),
            ),
            "PORT": config("DB_PORT", default=""),
            "OPTIONS": {
                "pool": {
                    "min_size": DB_POOL_MIN_SIZE,
                    "max_size": DB_POOL_MAX_SIZE,
                },
            },
        },
    }

    sslmode = config("DB_SSL_MODE", default=None)
    if sslmode:
        DATABASES["default"]["OPTIONS"]["sslmode"] = sslmode

    sslcertmode = config("DB_SSL_CERT_MODE", default=None)
    if sslcertmode:
        DATABASES["default"]["OPTIONS"]["sslcertmode"] = sslcertmode

else:
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": BASE_DIR / "db" / "db.sqlite3",
            "OPTIONS": {
                "timeout": 10,
                "transaction_mode": "IMMEDIATE",
                "init_command": (
                    "PRAGMA journal_mode=WAL;"
                    "PRAGMA synchronous=NORMAL;"
                    "PRAGMA mmap_size=134217728;"
                    "PRAGMA journal_size_limit=27103364;"
                    "PRAGMA cache_size=2000;"
                ),
            },
        },
    }

# Cache
# https://docs.djangoproject.com/en/stable/topics/cache/
CACHE_TIMEOUT = 86400  # 24 hours
REDIS_URL = config("REDIS_URL", default="redis://localhost:6379")
KEY_PREFIX = f"{REDIS_PREFIX}" if REDIS_PREFIX else ""
CACHES = {
    "default": {
        "BACKEND": "django_redis.cache.RedisCache",
        "LOCATION": REDIS_URL,
        "TIMEOUT": CACHE_TIMEOUT,
        "VERSION": 20,
        "KEY_PREFIX": KEY_PREFIX,
        "OPTIONS": {
            "CLIENT_CLASS": "django_redis.client.DefaultClient",
        },
    },
}
# REDIS_URL="" runs as a single container with a cache on disk
if not REDIS_URL:
    CACHES["default"] = {
        "BACKEND": "config.filecache.FileCache",
        "LOCATION": BASE_DIR / "db" / "cache",
        "TIMEOUT": CACHE_TIMEOUT,
        "VERSION": 20,
    }

# not using Memcached, ignore CacheKeyWarning
# https://docs.djangoproject.com/en/stable/topics/cache/#cache-key-warnings
warnings.simplefilter("ignore", CacheKeyWarning)


# Password validation
# https://docs.djangoproject.com/en/stable/ref/settings/#auth-password-validators

AUTH_PASSWORD_VALIDATORS = [
    {
        "NAME": "django.contrib.auth.password_validation.MinimumLengthValidator",
    },
]

# Logging
# https://docs.djangoproject.com/en/stable/topics/logging/
# what Settings > Advanced hands out: warnings and errors with every value removed
DIAGNOSTICS_FILE = BASE_DIR / "db" / "diagnostics.jsonl"

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "filters": {"redact_keys": {"()": "apikeys.redact.RedactKeys"}},
    "loggers": {
        "django.request": {"filters": ["redact_keys"]},
        "django.server": {"filters": ["redact_keys"]},
        "requests_ratelimiter.requests_ratelimiter": {
            "level": "WARNING",
        },
        "psycopg": {
            "level": "DEBUG" if DEBUG else "WARNING",
        },
        "urllib3": {
            "level": "WARNING",
        },
        "celery.utils.functional": {
            "level": "WARNING",
        },
        "fakeredis": {
            "level": "WARNING",
        },
    },
    "formatters": {
        "verbose": {
            # format consistent with gunicorn's
            "format": "[{asctime}] [{process}] [{levelname}] {message}",
            "datefmt": "%Y-%m-%d %H:%M:%S %z",
            "style": "{",
        },
    },
    "handlers": {
        "console": {
            "class": "logging.StreamHandler",
            "formatter": "verbose",
            "level": "DEBUG" if DEBUG else "INFO",
        },
        "diagnostics": {
            "class": "config.diagnostics.DiagnosticsHandler",
            "level": "WARNING",
        },
    },
    "root": {
        "handlers": ["console", "diagnostics"],
        "level": "DEBUG" if DEBUG else "INFO",
    },
}

# Internationalization
# https://docs.djangoproject.com/en/stable/topics/i18n/

LANGUAGE_CODE = "en"

LANGUAGES = [
    ("en", "English"),
    ("it-it", "Italiano"),
]

LOCALE_PATHS = [
    BASE_DIR / "locale",
]

TIME_ZONE = config("TZ", default="UTC")

USE_I18N = True

USE_TZ = True

# Static files (CSS, JavaScript, Images)
# https://docs.djangoproject.com/en/stable/howto/static-files/

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"

STATICFILES_DIRS = [BASE_DIR / "static"]

if BASE_URL:
    STATIC_URL = f"{BASE_URL}/static/"

# Default primary key field type
# https://docs.djangoproject.com/en/stable/ref/settings/#default-auto-field

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# Auth settings

LOGIN_URL = "account_login"

LOGIN_REDIRECT_URL = "home"

AUTH_USER_MODEL = "users.User"

# MediaLedger settings

# For CSV imports and the Trakt export archive
FILE_UPLOAD_MAX_MEMORY_SIZE = 50 * 1024 * 1024  # 50 MB

VERSION = config("VERSION", default="dev")

ADMIN_ENABLED = config("ADMIN_ENABLED", default=False, cast=bool)

TRACK_TIME = config("TRACK_TIME", default=True, cast=bool)

SPECTACULAR_ENABLE_SERVE = config(
    "SPECTACULAR_ENABLE_SERVE",
    default=DEBUG,
    cast=bool,
)

SPECTACULAR_LOCAL_SERVER = {
    "url": "http://localhost:8000/",
    "description": "Local development server",
}

SPECTACULAR_SETTINGS = {
    "TITLE": "MediaLedger API",
    "DESCRIPTION": "OpenAPI schema for MediaLedger's API",
    "VERSION": "0.1.2",
    "LICENSE": {
        "name": "GNU AFFERO GENERAL PUBLIC LICENSE v3.0",
        "url": "https://github.com/darthdemono/MediaLedger/blob/main/LICENSE",
    },
    "SERVERS": [{"url": BASE_URL}] if BASE_URL else [SPECTACULAR_LOCAL_SERVER],
    "SCHEMA_PATH_PREFIX": "/api/v1",
    "SERVE_INCLUDE_SCHEMA": False,
    "SORT_OPERATIONS": True,
    "COMPONENT_SPLIT_REQUEST": True,
    "PARSER_WHITELIST": [
        "rest_framework.parsers.JSONParser",
    ],
    "ENUM_ADD_EXPLICIT_BLANK_NULL_CHOICE": False,
    "POSTPROCESSING_HOOKS": [
        "drf_spectacular.hooks.postprocess_schema_enums",
        "api.schemas.polymorphic_any_of_hook",
    ],
    "ENUM_NAME_OVERRIDES": {
        "WorkKindEnum": "catalog.models.Kind",
        "EntitlementKindEnum": "ownership.models.Entitlement.Kind",
        "FranchiseKindEnum": "relations.models.Franchise.Kind",
        "TypeEnum": "relations.models.Relation.Type",
        "EventTypeEnum": "sports.models.Event.Type",
        "MediaStatusEnum": "api.helpers.MEDIA_STATUS_CHOICES",
        "SourceEnum": "api.helpers.SOURCES_VALID_LIST",
        "SourceCompleteEnum": "api.helpers.SOURCES_COMPLETE_VALID_LIST",
        "MediaTypeEnum": "api.helpers.MEDIA_TYPE_VALID_LIST",
        "MediaTypeCompleteEnum": "api.helpers.MEDIA_TYPE_COMPLETE_VALID_LIST",
    },
}

TZ = zoneinfo.ZoneInfo(TIME_ZONE)

IMG_NONE = "https://www.themoviedb.org/assets/2/v4/glyphicons/basic/glyphicons-basic-38-picture-grey-c2ebdbb057f2a7614185931650f8cee23fa137b93812ccb132b9df511df1cfac.svg"

REQUEST_TIMEOUT = 120  # seconds
PER_PAGE = 24

TMDB_API = config(
    "TMDB_API",
    default=secret(
        "TMDB_API_FILE",
        "61572be02f0a068658828f6396aacf60",
    ),
)
TMDB_NSFW = config("TMDB_NSFW", default=False, cast=bool)
TMDB_LANG = config("TMDB_LANG", default="en")

TVDB_API = config(
    "TVDB_API",
    default=secret(
        "TVDB_API_FILE",
        "91b5c503-23f1-4181-be23-64ad8b8e8bc1",
    ),
)

MAL_API = config(
    "MAL_API",
    default=secret(
        "MAL_API_FILE",
        "25b5581dafd15b3e7d583bb79e9a1691",
    ),
)
MAL_NSFW = config("MAL_NSFW", default=False, cast=bool)

MU_NSFW = config("MU_NSFW", default=False, cast=bool)

ANILIST_NSFW = config("ANILIST_NSFW", default=False, cast=bool)

IGDB_ID = config(
    "IGDB_ID",
    default=secret(
        "IGDB_ID_FILE",
        "8wqmm7x1n2xxtnz94lb8mthadhtgrt",
    ),
)
IGDB_SECRET = config(
    "IGDB_SECRET",
    default=secret(
        "IGDB_SECRET_FILE",
        "ovbq0hwscv58hu46yxn50hovt4j8kj",
    ),
)
IGDB_NSFW = config("IGDB_NSFW", default=False, cast=bool)

# BoardGameGeek API Token - Register at https://boardgamegeek.com/using_the_xml_api
BGG_API_TOKEN = config(
    "BGG_API_TOKEN",
    default=secret(
        "BGG_API_TOKEN_FILE",
        "92f43ab1-d1d5-4e18-8b82-d1f56dc12927",
    ),
)

STEAM_API_KEY = config(
    "STEAM_API_KEY",
    default=secret(
        "STEAM_API_KEY_FILE",
        "",
    ),  # Generate default key https://steamcommunity.com/dev/apikey
)

HARDCOVER_API = config(
    "HARDCOVER_API",
    default=secret(
        "HARDCOVER_API_FILE",
        "Bearer "
        "eyJhbGciOiJIUzI1NiJ9."
        "eyJpc3MiOiJIYXJkY292ZXIiLCJ2ZXJzaW9uIjoiOCIsImp0aSI6IjMzNDhiNGE1"
        "LWIzYTUtNDAxMy1hODU3LWQ4NGI1OTdmYmI3ZCIsImFwcGxpY2F0aW9uSWQi"
        "OjIsInN1YiI6IjM0OTUxIiwiYXVkIjoiMSIsImlkIjoiMzQ5NTEiLCJsb2dnZWRJ"
        "biI6dHJ1ZSwiaWF0IjoxNzc4ODQzMTE1LCJleHAiOjE4MTAzNzkxMTUsImh0dHBz"
        "Oi8vaGFzdXJhLmlvL2p3dC9jbGFpbXMiOnsieC1oYXN1cmEtYWxsb3dlZC1yb2xl"
        "cyI6WyJ1c2VyIl0sIngtaGFzdXJhLWRlZmF1bHQtcm9sZSI6InVzZXIiLCJ4"
        "LWhhc3VyYS1yb2xlIjoidXNlciIsIlgtaGFzdXJhLXVzZXItaWQiOiIzNDk1MSJ9"
        "LCJ1c2VyIjp7ImlkIjozNDk1MX19."
        "j4MVAEi_-w2N7DuiMgAxkfVc6RuKd88AHrOyzF5xLyU",
    ),
)
HARDCOVER_API = HARDCOVER_API.strip()
if not HARDCOVER_API.startswith("Bearer "):
    msg = "HARDCOVER_API must start with 'Bearer '."
    raise ImproperlyConfigured(msg)

COMICVINE_API = config(
    "COMICVINE_API",
    default=secret(
        "COMICVINE_API_FILE",
        "cdab0706269e4bca03a096fbc39920dadf7e4992",
    ),
)

TRAKT_API = config(
    "TRAKT_API",
    default=secret(
        "TRAKT_API_FILE",
        "b4d9702b11cfaddf5e863001f68ce9d4394b678926e8a3f64d47bf69a55dd0fe",
    ),
)

TRAKT_API_SECRET = config(
    "TRAKT_API_SECRET",
    default=secret(
        "TRAKT_API_SECRET_FILE",
        "",
    ),
)

ANILIST_ID = config(
    "ANILIST_ID",
    default=secret(
        "ANILIST_ID_FILE",
        "",
    ),
)

ANILIST_SECRET = config(
    "ANILIST_SECRET",
    default=secret(
        "ANILIST_SECRET_FILE",
        "",
    ),
)

SIMKL_ID = config(
    "SIMKL_ID",
    default=secret(
        "SIMKL_ID_FILE",
        "a973e57e85d94068315d5ac29669d85da8abc0fb7aff1d22e00e04bdf1882578",
    ),
)
SIMKL_SECRET = config(
    "SIMKL_SECRET",
    default=secret(
        "SIMKL_SECRET_FILE",
        "1b548a88ac7884a757cc58a552842913a9337f3cab3a4905836c6dc305dda316",
    ),
)


TESTING = False

# Third party settings

DEBUG_TOOLBAR_CONFIG = {
    "SKIP_TEMPLATE_PREFIXES": (
        "django/forms/widgets/",
        "admin/widgets/",
    ),
    "ROOT_TAG_EXTRA_ATTRS": "hx-preserve",
}

SELECT2_CACHE_BACKEND = "default"
SELECT2_JS = [
    "js/libraries/jquery-3.7.1.min.js",
    "js/libraries/select2-4.1.0.min.js",
]
SELECT2_I18N_PATH = "js/i18n"
SELECT2_CSS = [
    "css/libraries/select2-4.1.0.min.css",
]
SELECT2_THEME = "tailwindcss-4"

# Jellyfin mirror (Availability only). Both must be set to enable it.
LASTFM_API_KEY = config("LASTFM_API_KEY", default=secret("LASTFM_API_KEY_FILE", ""))
LASTFM_USER = config("LASTFM_USER", default="")
# Sending plays out: the shared secret, and the session key from "Connect Last.fm"
# Optional: show where a title is on your *arr stack, and request it from Seerr
RADARR_URL = config("RADARR_URL", default="")
RADARR_API_KEY = config("RADARR_API_KEY", default=secret("RADARR_API_KEY_FILE", ""))
SONARR_URL = config("SONARR_URL", default="")
SONARR_API_KEY = config("SONARR_API_KEY", default=secret("SONARR_API_KEY_FILE", ""))
SEERR_URL = config("SEERR_URL", default="")
SEERR_API_KEY = config("SEERR_API_KEY", default=secret("SEERR_API_KEY_FILE", ""))

# Local copies of cover art, capped at this many megabytes; 0 keeps it off
POSTER_CACHE_MB = config("POSTER_CACHE_MB", default=0, cast=int)
POSTER_CACHE_DIR = BASE_DIR / "db" / "posters"

LASTFM_SECRET = config("LASTFM_SECRET", default=secret("LASTFM_SECRET_FILE", ""))
LASTFM_SESSION_KEY = config(
    "LASTFM_SESSION_KEY", default=secret("LASTFM_SESSION_KEY_FILE", "")
)
ML_SCROBBLE_TO = config("ML_SCROBBLE_TO", default="lastfm,listenbrainz", cast=Csv())
# Sources besides direct submissions whose new plays are sent on
ML_SCROBBLE_SOURCES = config(
    "ML_SCROBBLE_SOURCES", default="navidrome,manual,koito-web", cast=Csv()
)
# Players that already scrobble a service themselves, so it is not sent twice
ML_SCROBBLE_SKIP = {
    "lastfm": config("ML_SCROBBLE_SKIP_LASTFM", default="navidrome", cast=Csv()),
    "listenbrainz": config("ML_SCROBBLE_SKIP_LISTENBRAINZ", default="", cast=Csv()),
}
# ListenBrainz: relay every submission on, and pull history back, with one token.
LISTENBRAINZ_URL = config("LISTENBRAINZ_URL", default="https://api.listenbrainz.org")
LISTENBRAINZ_TOKEN = config(
    "LISTENBRAINZ_TOKEN", default=secret("LISTENBRAINZ_TOKEN_FILE", "")
)
LISTENBRAINZ_USER = config("LISTENBRAINZ_USER", default="")
# Navidrome: mirror its albums as "in your server" (Subsonic API key).
NAVIDROME_URL = config("NAVIDROME_URL", default="")
NAVIDROME_API_KEY = config(
    "NAVIDROME_API_KEY", default=secret("NAVIDROME_API_KEY_FILE", "")
)
# Read-only service account for cover art and now playing (Subsonic token login).
NAVIDROME_USER = config("NAVIDROME_USER", default="")
NAVIDROME_PASSWORD = config(
    "NAVIDROME_PASSWORD", default=secret("NAVIDROME_PASSWORD_FILE", "")
)
# Jellyfin key used only to read what is playing and to proxy posters.
JELLYFIN_NOW_KEY = config(
    "JELLYFIN_NOW_KEY", default=secret("JELLYFIN_NOW_KEY_FILE", "")
)
# Who is who: "navidrome_name:medialedger_name,..." for each server. A player that
# is not listed here is not shown to anyone, unless MediaLedger has one account.
# True lets the old per-user token act on the API again, not only on webhooks.
ML_LEGACY_TOKEN = config("ML_LEGACY_TOKEN", default=False, cast=bool)
ML_NAVIDROME_USERS = config("ML_NAVIDROME_USERS", default="")
# Which account Last.fm and ListenBrainz sync into; empty means the first one.
ML_SYNC_USER = config("ML_SYNC_USER", default="")
ML_NAVIDROME_DB = config("ML_NAVIDROME_DB", default="")  # path to navidrome.db
ML_STEAM_USERS = config("ML_STEAM_USERS", default="")  # "steamid64:medialedger_name"
ML_JELLYFIN_USERS = config("ML_JELLYFIN_USERS", default="")
JELLYFIN_URL = config("JELLYFIN_URL", default="")
JELLYFIN_API_KEY = config(
    "JELLYFIN_API_KEY", default=secret("JELLYFIN_API_KEY_FILE", "")
)
ML_JELLYFIN_USER = config("ML_JELLYFIN_USER", default="")
# Put server titles you do not track on the lists as "Available, not planned".
ML_JELLYFIN_LISTS = config("ML_JELLYFIN_LISTS", default=True, cast=bool)

# More server mirrors (Availability only). Each needs its address and its key.
PLEX_URL = config("PLEX_URL", default="")
PLEX_TOKEN = config("PLEX_TOKEN", default=secret("PLEX_TOKEN_FILE", ""))
EMBY_URL = config("EMBY_URL", default="")
EMBY_API_KEY = config("EMBY_API_KEY", default=secret("EMBY_API_KEY_FILE", ""))
AUDIOBOOKSHELF_URL = config("AUDIOBOOKSHELF_URL", default="")
AUDIOBOOKSHELF_TOKEN = config(
    "AUDIOBOOKSHELF_TOKEN", default=secret("AUDIOBOOKSHELF_TOKEN_FILE", "")
)
KOMGA_URL = config("KOMGA_URL", default="")
KOMGA_API_KEY = config("KOMGA_API_KEY", default=secret("KOMGA_API_KEY_FILE", ""))
# Optional OMDb key: IMDb, Rotten Tomatoes and Metacritic ratings on work pages.
OMDB_API_KEY = config("OMDB_API_KEY", default=secret("OMDB_API_KEY_FILE", ""))
# Path of a yt-dlp program you installed, for video sites without an open API.
ML_YTDLP_CMD = config("ML_YTDLP_CMD", default="")
# Plugins: trusted Ed25519 public keys (base64, comma separated) and the hosts a
# plugin may reach. With keys set, unsigned plugins are refused.
ML_PLUGIN_KEYS = config("ML_PLUGIN_KEYS", default="", cast=Csv())
ML_PLUGIN_NETWORK = config("ML_PLUGIN_NETWORK", default="", cast=Csv())
# Passphrase for encrypted backups and password of the upload target.
ML_BACKUP_PASSPHRASE = config(
    "ML_BACKUP_PASSPHRASE", default=secret("ML_BACKUP_PASSPHRASE_FILE", "")
)
ML_BACKUP_UPLOAD_PASSWORD = config(
    "ML_BACKUP_UPLOAD_PASSWORD",
    default=secret("ML_BACKUP_UPLOAD_PASSWORD_FILE", ""),
)

# Backups: set ML_BACKUP_DIR to enable the daily "Backup" job.
ML_BACKUP_DIR = config("ML_BACKUP_DIR", default="")
ML_BACKUP_KEEP = config("ML_BACKUP_KEEP", default=7, cast=int)
# Scratch folder for sandboxed plugins (None means the system temp folder).
# Folder of installed plugins, listed on the Plugins page.
ML_PLUGIN_DIR = config("ML_PLUGIN_DIR", default="")
# https address of a JSON list of plugins offered on the Plugins page
ML_PLUGIN_CATALOGUE = config("ML_PLUGIN_CATALOGUE", default="")
PLUGIN_SCRATCH = config("ML_PLUGIN_SCRATCH", default=None) or None

# Optional TOML policy with any number of backup jobs (see docs/ledger.md).
ML_BACKUP_POLICY = config("ML_BACKUP_POLICY", default="")

# Steam import records ownership as Entitlements and no longer adds never-played
# games to Planning (set to False for Yamtrack's old behaviour).
ML_STEAM_OWNERSHIP = config("ML_STEAM_OWNERSHIP", default=True, cast=bool)

# Background jobs (see config/jobs.py)

# django_celery_beat reads this for its crontab time zone
CELERY_TIMEZONE = TIME_ZONE
JOBS_EAGER = False  # tests run jobs inline
JOBS_LOCK_FILE = config("JOBS_LOCK_FILE", default="/tmp/medialedger-jobs.lock")  # noqa: S108
JOBS_RESULT_EXPIRES = 60 * 60 * 24 * 7  # 7 days

DAILY_DIGEST_HOUR = config(
    "DAILY_DIGEST_HOUR",
    default=8,
    cast=int,
)
USER_MESSAGE_RETENTION_DAYS = config(
    "USER_MESSAGE_RETENTION_DAYS",
    default=30,
    cast=int,
)
# TheSportsDB publishes "123" as its free key
SPORTSDB_KEY = config("SPORTSDB_KEY", default="123")

JOBS_SCHEDULE = {
    "reload_calendar": {
        "task": "Reload calendar",
        "schedule": 60 * 60 * 24,  # every 24 hours
    },
    "send_release_notifications": {
        "task": "Send release notifications",
        "schedule": 60 * 10,  # every 10 minutes
    },
    "send_daily_digest": {
        "task": "Send daily digest",
        "schedule": crontab(hour=DAILY_DIGEST_HOUR, minute=0),
    },
    "catch_up_digest": {
        "task": "Catch-up digest",
        "schedule": crontab(hour=DAILY_DIGEST_HOUR, minute=5),
    },
    "fixture_alerts": {
        "task": "Fixture alerts",
        "schedule": crontab(hour=DAILY_DIGEST_HOUR, minute=10),
    },
    "sync_ledger": {
        "task": "Sync ledger",
        "schedule": 60 * 60,  # hourly
    },
    "compare_ledger": {
        "task": "Compare ledger",
        "schedule": 60 * 60 * 24,  # daily
    },
    "refresh_relations": {
        "task": "Refresh relations",
        "schedule": 60 * 60 * 24 * 7,  # weekly
    },
    "send_scrobbles": {"task": "Send scrobbles", "schedule": 60 * 5},
    "check_syncs": {"task": "Check syncs", "schedule": 60 * 60},
    "weekly_digest": {"task": "Weekly music digest", "schedule": 60 * 60 * 24 * 7},
    "evening_checkin": {
        "task": "Evening check-in",
        "schedule": crontab(hour=20, minute=30),
    },
    "leaving_soon": {"task": "Leaving subscriptions", "schedule": 60 * 60 * 24},
    "sync_navidrome": {"task": "Sync Navidrome listens", "schedule": 60 * 10},
    "sync_loved": {"task": "Sync loved songs", "schedule": 60 * 60},
    "sync_jellyfin_history": {"task": "Sync Jellyfin history", "schedule": 60 * 10},
    "fill_anime_formats": {"task": "Fill anime formats", "schedule": 60 * 60},
    "sync_fixtures": {"task": "Sync fixtures", "schedule": 60 * 60 * 12},
    "plan_reminders": {
        "task": "Plan reminders",
        "schedule": crontab(hour=DAILY_DIGEST_HOUR, minute=15),
    },
    "cleanup_user_messages": {
        "task": "Cleanup user messages",
        "schedule": 60 * 60 * 24,  # every 24 hours
    },
}

if ML_BACKUP_DIR or ML_BACKUP_POLICY:
    JOBS_SCHEDULE["backup"] = {"task": "Backup", "schedule": 60 * 60}

# Jobs that run only while every listed setting has a value. Keys can arrive
# from the admin panel while the app runs, so config.jobs checks these live.
OPTIONAL_JOBS = {
    "mirror_plex": (("PLEX_URL", "PLEX_TOKEN"), "Mirror Plex", 60 * 60 * 6),
    "mirror_emby": (("EMBY_URL", "EMBY_API_KEY"), "Mirror Emby", 60 * 60 * 6),
    "mirror_audiobookshelf": (
        ("AUDIOBOOKSHELF_URL", "AUDIOBOOKSHELF_TOKEN"),
        "Mirror Audiobookshelf",
        60 * 60 * 6,
    ),
    "mirror_komga": (("KOMGA_URL", "KOMGA_API_KEY"), "Mirror Komga", 60 * 60 * 6),
    "mirror_jellyfin": (
        ("JELLYFIN_URL", "JELLYFIN_API_KEY"),
        "Mirror Jellyfin",
        60 * 60 * 6,  # every 6 hours
    ),
    "sync_lastfm": (("LASTFM_API_KEY", "LASTFM_USER"), "Sync Last.fm", 60 * 60),
    "mirror_navidrome": (
        ("NAVIDROME_URL", "NAVIDROME_PASSWORD"),
        "Mirror Navidrome",
        60 * 60 * 6,
    ),
    "sync_listenbrainz": (
        ("LISTENBRAINZ_TOKEN", "LISTENBRAINZ_USER"),
        "Sync ListenBrainz",
        60 * 60,
    ),
}

IS_PROD = not any(cmd in sys.argv for cmd in ("runserver", "test"))
if IS_PROD:
    ALLAUTH_TRUSTED_CLIENT_IP_HEADER = "X-Real-IP"
if CSRF_TRUSTED_ORIGINS:
    # Check if all origins start with http:// or https://
    all_http = all(
        origin.startswith("http://") for origin in CSRF_TRUSTED_ORIGINS if origin
    )
    all_https = all(
        origin.startswith("https://") for origin in CSRF_TRUSTED_ORIGINS if origin
    )

    if all_http:
        ACCOUNT_DEFAULT_HTTP_PROTOCOL = "http"
    elif all_https:
        ACCOUNT_DEFAULT_HTTP_PROTOCOL = "https"
    else:
        # Mixed protocols or invalid formats, use config value
        ACCOUNT_DEFAULT_HTTP_PROTOCOL = config(
            "ACCOUNT_DEFAULT_HTTP_PROTOCOL",
            default="https",
        )
else:
    # Empty CSRF_TRUSTED_ORIGINS, default to http
    ACCOUNT_DEFAULT_HTTP_PROTOCOL = "http"

ACCOUNT_LOGOUT_REDIRECT_URL = config(
    "ACCOUNT_LOGOUT_REDIRECT_URL",
    default="/accounts/login/?loggedout=1",
)
ACCOUNT_SESSION_REMEMBER = True
ACCOUNT_USER_MODEL_EMAIL_FIELD = None
ACCOUNT_FORMS = {
    "login": "users.forms.CustomLoginForm",
    "signup": "users.forms.CustomSignupForm",
}

if BASE_URL:
    # Join base only if relative URL
    if not urlparse(ACCOUNT_LOGOUT_REDIRECT_URL).netloc:
        ACCOUNT_LOGOUT_REDIRECT_URL = urljoin(BASE_URL, ACCOUNT_LOGOUT_REDIRECT_URL)
    SESSION_COOKIE_PATH = BASE_URL + "/"

SOCIALACCOUNT_LOGIN_ON_GET = True

SOCIAL_PROVIDERS = config("SOCIAL_PROVIDERS", default="", cast=Csv())
INSTALLED_APPS += SOCIAL_PROVIDERS

SOCIALACCOUNT_PROVIDERS = config(
    "SOCIALACCOUNT_PROVIDERS",
    default=secret(
        "SOCIALACCOUNT_PROVIDERS_FILE",
        default="{}",
    ),
    cast=json.loads,
)

SOCIALACCOUNT_ONLY = config("SOCIALACCOUNT_ONLY", default=False, cast=bool)
if SOCIALACCOUNT_ONLY:
    ACCOUNT_EMAIL_VERIFICATION = "none"

REGISTRATION = config("REGISTRATION", default=True, cast=bool)
if not REGISTRATION:
    ACCOUNT_ADAPTER = "users.account_adapter.NoNewUsersAccountAdapter"

REDIRECT_LOGIN_TO_SSO = config("REDIRECT_LOGIN_TO_SSO", default=False, cast=bool)

SESSION_COOKIE_AGE = config("SESSION_COOKIE_AGE", default=60 * 60 * 24 * 14, cast=int)
ML_SAVE_ANALYZER_CMD = config("ML_SAVE_ANALYZER_CMD", default="")
ML_LEGENDARY_CMD = config("ML_LEGENDARY_CMD", default="legendary")
STEAMGRIDDB_API_KEY = config(
    "STEAMGRIDDB_API_KEY", default=secret("STEAMGRIDDB_API_KEY_FILE", "")
)
