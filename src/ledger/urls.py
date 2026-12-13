from django.urls import path

from ledger import views

urlpatterns = [
    path("diary/", views.diary, name="ml_diary"),
    path("library/", views.library, name="ml_library"),
    path("data/", views.data, name="ml_data"),
    path("export/jsonl", views.export_jsonl_view, name="ml_export_jsonl"),
    path("export/markdown", views.export_markdown_view, name="ml_export_markdown"),
    path("work/<int:work_id>/", views.work_detail, name="ml_work"),
    path("work/<int:work_id>/log", views.log, name="ml_log"),
    path("work/<int:work_id>/rate", views.rate, name="ml_rate"),
]
