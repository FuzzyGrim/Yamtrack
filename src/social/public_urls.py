from django.urls import path

from social import share_views

urlpatterns = [
    path("u/<str:username>/shared", share_views.shared, name="ml_shared"),
    path(
        "u/<str:username>/work/<int:work_id>",
        share_views.shared_work,
        name="ml_shared_work",
    ),
    path(
        "u/<str:username>/list/<int:list_id>",
        share_views.shared_list,
        name="ml_shared_list",
    ),
    path(
        "u/<str:username>/list/<int:list_id>-<slug:slug>",
        share_views.shared_list,
        name="ml_shared_list_slug",
    ),
    path(
        "u/<str:username>/shared.json",
        share_views.shared_json,
        name="ml_shared_json",
    ),
    path("u/<str:username>/feed.atom", share_views.feed, name="ml_feed"),
    path(
        "u/<str:username>/list/<int:list_id>/feed.atom",
        share_views.list_feed,
        name="ml_list_feed",
    ),
]
