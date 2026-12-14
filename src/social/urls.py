from django.urls import path

from social import views

urlpatterns = [
    path("", views.home, name="ml_social"),
    path("friends/request", views.friend_request, name="ml_friend_request"),
    path(
        "friends/<int:friendship_id>/accept",
        views.friend_accept,
        name="ml_friend_accept",
    ),
    path("plans/new", views.plan_create, name="ml_plan_new"),
    path("plans/<int:plan_id>/", views.plan_detail, name="ml_plan"),
    path("plans/<int:plan_id>/member", views.plan_member, name="ml_plan_member"),
    path("plans/<int:plan_id>/item", views.plan_item, name="ml_plan_item"),
    path("work/<int:work_id>/comments", views.work_comments, name="ml_comments"),
]
