from django.urls import path

from gameplay import views

urlpatterns = [
    path("<int:work_id>/mode", views.set_mode, name="gp_mode"),
    path("<int:work_id>/run", views.add_run, name="gp_run"),
    path("<int:work_id>/rank", views.add_rank, name="gp_rank"),
    path("<int:work_id>/import", views.import_data, name="gp_import"),
    path("<int:work_id>/fetch", views.fetch_achievements, name="gp_fetch"),
    path("<int:work_id>/art", views.fetch_art, name="gp_art"),
]
