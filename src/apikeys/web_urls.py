"""Settings page routes for API keys, mounted at /settings/api-keys/."""

from django.urls import path

from apikeys import views

urlpatterns = [
    path("", views.settings_page, name="apikeys_settings"),
    path("calendar/", views.settings_calendar, name="apikeys_calendar"),
    path("<int:pk>/revoke/", views.settings_revoke, name="apikeys_revoke"),
]
