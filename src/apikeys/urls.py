"""API routes for API keys, mounted at /apis/web/v1/user/."""

from django.urls import path

from apikeys import views

urlpatterns = [
    path("", views.whoami, name="apikeys_whoami"),
    path("apikeys", views.apikey_collection, name="apikeys_collection"),
    path("apikeys/<int:pk>", views.apikey_detail, name="apikeys_detail"),
]
