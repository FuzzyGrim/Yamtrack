from django.urls import path

from relations import views

urlpatterns = [
    path("work/<int:work_id>/relate", views.add_relation, name="ml_relate"),
    path(
        "work/<int:work_id>/franchise", views.join_franchise, name="ml_join_franchise"
    ),
    path("work/<int:work_id>/soundtrack", views.soundtrack, name="ml_soundtrack"),
    path("relations/review", views.review, name="ml_review"),
    path("relations/<int:relation_id>/decide", views.decide, name="ml_decide"),
    path("franchises/", views.franchises, name="ml_franchises"),
    path("franchise/<int:franchise_id>/", views.franchise, name="ml_franchise"),
]
