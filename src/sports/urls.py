from django.urls import path

from sports import views

urlpatterns = [
    path("", views.event_list, name="ml_events"),
    path("add", views.event_add, name="ml_event_add"),
    path("<int:event_id>/", views.event_detail, name="ml_event"),
    path("<int:event_id>/attend", views.event_attend, name="ml_event_attend"),
]
