from django.urls import path

from users import accounts, views

urlpatterns = [
    path("settings/account", views.account, name="account"),
    path("settings/theme", accounts.set_theme, name="set_theme"),
    path("settings/rating-scale", accounts.set_rating_scale, name="set_rating_scale"),
    path("settings/avatar", accounts.upload_avatar, name="upload_avatar"),
    path("avatar/<str:username>", accounts.avatar, name="avatar"),
    path("settings/accounts/add", accounts.add_sub_account, name="add_sub_account"),
    path(
        "settings/accounts/switch/<str:username>",
        accounts.switch_account,
        name="switch_account",
    ),
    path("settings/accounts/back", accounts.switch_back, name="switch_back"),
    path("settings/notifications", views.notifications, name="notifications"),
    path("notifications/search/", views.search_items, name="search_notification_items"),
    path(
        "notifications/exclude/",
        views.exclude_item,
        name="exclude_notification_item",
    ),
    path(
        "notifications/include/",
        views.include_item,
        name="include_notification_item",
    ),
    path("test_notification", views.test_notification, name="test_notification"),
    path("settings/preferences", views.preferences, name="preferences"),
    path("settings/sidebar", views.nav_settings, name="nav_settings"),
    path("settings/lists", views.list_settings, name="list_settings"),
    path("settings/catch-up", views.catch_up_settings, name="catch_up_settings"),
    path("settings/integrations", views.integrations, name="integrations"),
    path("settings/import", views.import_data, name="import_data"),
    path("settings/public", views.public_pages, name="public_pages"),
    path("settings/export", views.export_data, name="export_data"),
    path("settings/advanced", views.advanced, name="advanced"),
    path("settings/report", views.problem_report, name="problem_report"),
    path("client-error", views.client_error, name="client_error"),
    path("settings/about", views.about, name="about"),
    path(
        "delete_import_schedule",
        views.delete_import_schedule,
        name="delete_import_schedule",
    ),
    path("regenerate_token", views.regenerate_token, name="regenerate_token"),
    path("clear_search_cache", views.clear_search_cache, name="clear_search_cache"),
    path(
        "update_plex_usernames",
        views.update_plex_usernames,
        name="update_plex_usernames",
    ),
    path(
        "update_jellyfin_webhook_events",
        views.update_jellyfin_webhook_events,
        name="update_jellyfin_webhook_events",
    ),
]
