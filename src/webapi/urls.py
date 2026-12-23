"""Routes for the web API, mounted at /apis/web/v1/."""

from django.urls import path

from webapi import (
    account_views,
    activity_views,
    auth_views,
    entity_views,
    export_views,
    listens_views,
    search_views,
    stats_views,
    top_views,
    write_views,
)
from webapi.dispatch import by_method

urlpatterns = [
    path("login", auth_views.login_view, name="webapi_login"),
    path("logout", auth_views.logout_view, name="webapi_logout"),
    path("config", auth_views.config, name="webapi_config"),
    path("health", auth_views.health, name="webapi_health"),
    path(
        "listens",
        by_method(
            GET=listens_views.listens,
            POST=listens_views.add_listen,
            DELETE=listens_views.delete_listen,
        ),
        name="webapi_listens",
    ),
    path("user", by_method(GET=account_views.me, PATCH=account_views.update)),
    path("data", account_views.purge, name="webapi_data"),
    path("export", export_views.export, name="webapi_export"),
    path("now-playing", listens_views.now_playing, name="webapi_now_playing"),
    path("top/tracks", top_views.top_tracks, name="webapi_top_tracks"),
    path("top/albums", top_views.top_albums, name="webapi_top_albums"),
    path("top/artists", top_views.top_artists, name="webapi_top_artists"),
    path("stats", stats_views.stats, name="webapi_stats"),
    path("summary", stats_views.summary, name="webapi_summary"),
    path("first-activity", activity_views.first_activity, name="webapi_first_activity"),
    path(
        "listen-activity", activity_views.listen_activity, name="webapi_listen_activity"
    ),
    path("search", search_views.search, name="webapi_search"),
]

for kind in ("artists", "albums", "tracks"):
    base = f"{kind[:-1]}/<int:pk>"
    routes = {
        "": by_method(
            GET=entity_views.detail,
            PATCH=write_views.update,
            DELETE=write_views.delete,
        ),
        "/aliases": by_method(
            GET=entity_views.aliases,
            POST=write_views.add_alias,
            DELETE=write_views.delete_alias,
        ),
        "/aliases/primary": write_views.primary_alias,
        "/merge": write_views.merge,
        "/interest": entity_views.interest,
    }
    if kind != "tracks":
        routes["/image"] = write_views.image
    if kind == "albums":
        routes["/artists"] = entity_views.artists
        routes["/artists/<int:artist_id>"] = write_views.primary
    if kind == "tracks":
        routes["/artists"] = by_method(
            GET=entity_views.artists, POST=write_views.add_artists
        )
        routes["/artists/<int:artist_id>"] = by_method(
            PATCH=write_views.primary, DELETE=write_views.remove_artist
        )
    urlpatterns += [
        path(base + suffix, view, {"kind": kind}) for suffix, view in routes.items()
    ]
