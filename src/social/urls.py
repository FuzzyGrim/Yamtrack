from django.urls import path

from social import feeds, guest, share_views, views

urlpatterns = [
    path("", views.home, name="ml_social"),
    path("notifications/", views.notifications, name="ml_notifications"),
    path("feed/", share_views.friends_feed, name="ml_friends_feed"),
    path("compare/<str:username>/", share_views.compare, name="ml_compare"),
    path("guest-ratings/", guest.ratings, name="guest_ratings"),
    path("react/<str:username>/<int:work_id>", share_views.react, name="ml_react"),
    path("wants/", views.wants_page, name="ml_wants"),
    path("wants/bulk", views.wants_bulk, name="ml_wants_bulk"),
    path("wants/<int:work_id>/add", views.want_add, name="ml_want_add"),
    path("wants/<int:work_id>/remove", views.want_remove, name="ml_want_remove"),
    path("wants/<int:work_id>/start", views.want_start, name="ml_want_start"),
    path("groups", share_views.groups, name="ml_groups"),
    path(
        "work/<int:work_id>/visibility",
        share_views.set_visibility,
        name="ml_visibility",
    ),
    path(
        "list/<int:list_id>/visibility",
        share_views.set_list_visibility,
        name="ml_list_visibility",
    ),
    path("plans/<int:plan_id>/together", views.plan_together, name="ml_plan_together"),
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
    path("plans/<int:plan_id>/rsvp", views.plan_rsvp, name="ml_plan_rsvp"),
    path("plans/<int:plan_id>/vote", views.plan_vote, name="ml_plan_vote"),
    path("plans/ics/<str:token>.ics", feeds.plans_ics, name="ml_plans_ics"),
    path("work/<int:work_id>/comments", views.work_comments, name="ml_comments"),
]
