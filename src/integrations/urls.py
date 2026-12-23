from django.urls import path

from integrations import key_views, run_views, sync_views, views, watch_views

urlpatterns = [
    path("who-watched/", watch_views.who_watched, name="who_watched"),
    path("import/runs", run_views.runs, name="import_runs"),
    path("import/runs/<int:run_id>", run_views.report, name="import_report"),
    path("import/runs/<int:run_id>/undo", run_views.undo, name="import_undo"),
    path(
        "import/runs/<int:run_id>/remove",
        run_views.remove_entry,
        name="import_remove",
    ),
    path("import/triage", run_views.triage, name="import_triage"),
    path("settings/integrations/sync", sync_views.sync_settings, name="sync_settings"),
    path(
        "settings/integrations/sync/loved",
        sync_views.sync_loved_now,
        name="sync_loved_now",
    ),
    path(
        "settings/integrations/sync/playlist",
        sync_views.playlist,
        name="navidrome_playlist",
    ),
    path(
        "settings/integrations/sync/collection/<int:franchise_id>",
        sync_views.collection,
        name="jellyfin_collection",
    ),
    path("settings/integrations/keys", key_views.keys, name="provider_keys"),
    path("import/trakt-oauth", views.trakt_oauth, name="trakt_oauth"),
    path(
        "import/trakt/private",
        views.import_trakt_private,
        name="import_trakt_private",
    ),
    path("import/trakt/public", views.import_trakt_public, name="import_trakt_public"),
    path("import/trakt/export", views.import_trakt_export, name="import_trakt_export"),
    path("import/simkl-oauth", views.simkl_oauth, name="simkl_oauth"),
    path(
        "import/simkl_private",
        views.import_simkl_private,
        name="import_simkl_private",
    ),
    path("import/mal", views.import_mal, name="import_mal"),
    path("import/anilist/oauth", views.anilist_oauth, name="import_anilist_oauth"),
    path(
        "import/anilist/private",
        views.import_anilist_private,
        name="import_anilist_private",
    ),
    path(
        "import/anilist/public",
        views.import_anilist_public,
        name="import_anilist_public",
    ),
    path("import/kitsu", views.import_kitsu, name="import_kitsu"),
    path("import/yamtrack", views.import_yamtrack, name="import_yamtrack"),
    path("import/hltb", views.import_hltb, name="import_hltb"),
    path("import/steam", views.import_steam, name="import_steam"),
    path("import/jellyfin", views.import_jellyfin, name="import_jellyfin"),
    path("import/imdb", views.import_imdb, name="import_imdb"),
    path("import/goodreads", views.import_goodreads, name="import_goodreads"),
    path("import/letterboxd", views.import_letterboxd, name="import_letterboxd"),
    path("import/storygraph", views.import_storygraph, name="import_storygraph"),
    path("export/csv", views.export_csv, name="export_csv"),
    path("export/<str:service>", views.export_service, name="export_service"),
    path(
        "webhook/jellyfin/<str:token>",
        views.jellyfin_webhook,
        name="jellyfin_webhook",
    ),
    path(
        "webhook/kodi/<str:token>",
        views.kodi_webhook,
        name="kodi_webhook",
    ),
    path(
        "webhook/plex/<str:token>",
        views.plex_webhook,
        name="plex_webhook",
    ),
    path(
        "webhook/emby/<str:token>",
        views.emby_webhook,
        name="emby_webhook",
    ),
]
