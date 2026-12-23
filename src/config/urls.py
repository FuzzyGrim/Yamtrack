"""MediaLedger base URL Configuration.

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/stable/topics/http/urls/

"""

from allauth.account import views as allauth_account_views
from allauth.socialaccount import views as allauth_social_account_views
from allauth.urls import build_provider_urlpatterns
from django.conf import settings
from django.contrib import admin
from django.contrib.auth.decorators import login_not_required
from django.urls import include, path
from django.utils import timezone
from django.views.decorators.http import last_modified
from django.views.i18n import JavaScriptCatalog
from health_check.views import HealthCheckView
from redis.asyncio import Redis as RedisClient

from listens import lastfm as listens_lastfm
from listens import views as listens_views
from webapi import entity_views

last_modified_date = timezone.now()

urlpatterns = [
    path(
        "jsi18n/",
        login_not_required(
            last_modified(lambda req, **kw: last_modified_date)(  # noqa: ARG005
                JavaScriptCatalog.as_view()
            )
        ),
        name="javascript-catalog",
    ),
    path("1/", include("listens.urls")),
    path("apis/listenbrainz/1/", include("listens.urls")),
    path("apis/listenbrainz/", include("listens.urls")),
    path("2.0/", listens_lastfm.api, name="lastfm_api"),
    path("apis/web/v1/user/", include("apikeys.urls")),
    path("apis/web/v1/", include("webapi.urls")),
    path("image/<str:image_id>/<str:filename>", entity_views.image),
    path("settings/api-keys/", include("apikeys.web_urls")),
    path("", include("listens.web_urls")),
    path("api/v1/homepage/summary", listens_views.homepage_summary),
    path("ml/social/", include("social.urls")),
    path("", include("social.public_urls")),
    path("ml/events/", include("sports.urls")),
    path("ml/", include("ledger.urls")),
    path("ml/", include("relations.urls")),
    path("ml/play/", include("gameplay.urls")),
    path("ml/plugins/", include("plugins.urls")),
    path("", include("app.urls")),
    path("", include("integrations.urls")),
    path("", include("users.urls")),
    path("", include("lists.urls")),
    path("", include("events.urls")),
    path("select2/", include("django_select2.urls")),
    path(
        "health/",
        login_not_required(
            HealthCheckView.as_view(
                checks=[
                    "health_check.Cache",
                    "health_check.Database",
                    *(
                        [
                            (
                                "health_check.contrib.redis.Redis",
                                {
                                    "client_factory": lambda: RedisClient.from_url(
                                        settings.REDIS_URL
                                    )
                                },
                            )
                        ]
                        if settings.REDIS_URL
                        else []
                    ),
                ]
            )
        ),
    ),
    path("api/v1/", include("api.urls")),
]

# Build the accounts URLs
account_patterns = [
    # see allauth/account/urls.py
    # login, logout, signup, account_inactive
    path("login/", allauth_account_views.login, name="account_login"),
    path("logout/", allauth_account_views.logout, name="account_logout"),
    path("signup/", allauth_account_views.signup, name="account_signup"),
    path(
        "account_inactive/",
        allauth_account_views.account_inactive,
        name="account_inactive",
    ),
    # social account base urls, see allauth/socialaccount/urls.py
    path(
        "3rdparty/",
        include(
            [
                path(
                    "login/cancelled/",
                    allauth_social_account_views.login_cancelled,
                    name="socialaccount_login_cancelled",
                ),
                path(
                    "login/error/",
                    allauth_social_account_views.login_error,
                    name="socialaccount_login_error",
                ),
                path(
                    "signup/",
                    allauth_social_account_views.signup,
                    name="socialaccount_signup",
                ),
                path(
                    "",
                    allauth_social_account_views.connections,
                    name="socialaccount_connections",
                ),
            ],
        ),
    ),
    *build_provider_urlpatterns(),
]

# Add the accounts URLs to the main urlpatterns
urlpatterns.append(path("accounts/", include(account_patterns)))

if settings.ADMIN_ENABLED:
    urlpatterns.append(path("admin/", admin.site.urls))

# Add debug toolbar if in DEBUG mode
if settings.DEBUG:
    urlpatterns.append(path("__debug__/", include("debug_toolbar.urls")))
