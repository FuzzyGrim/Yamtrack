from django.urls import path

from sports import views

urlpatterns = [
    path("", views.event_list, name="ml_events"),
    path("add", views.event_add, name="ml_event_add"),
    path("follow", views.follow_add, name="ml_follow_add"),
    path("follow/<int:follow_id>/remove", views.follow_remove, name="ml_follow_remove"),
    path("calendar/<str:token>.ics", views.events_ics, name="ml_events_ics"),
    path("<int:event_id>/", views.event_detail, name="ml_event"),
    path("<int:event_id>/attend", views.event_attend, name="ml_event_attend"),
]
