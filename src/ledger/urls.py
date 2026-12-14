from django.urls import path

from catalog import views as catalog_views
from ledger import diary_views, queue_views, views
from ownership import views as ownership_views

urlpatterns = [
    path("library/import", ownership_views.import_library, name="ml_import_library"),
    path(
        "work/<int:work_id>/possession",
        ownership_views.add_possession,
        name="ml_add_possession",
    ),
    path("work/<int:work_id>/facets", catalog_views.edit_facets, name="ml_facets"),
    path("browse/", catalog_views.browse, name="ml_browse"),
    path("duplicates/", catalog_views.duplicates, name="ml_duplicates"),
    path("duplicates/merge", catalog_views.merge_works, name="ml_merge"),
    path("library/", views.library, name="ml_library"),
    path("data/", views.data, name="ml_data"),
    path("export/jsonl", views.export_jsonl_view, name="ml_export_jsonl"),
    path("status", views.status, name="ml_status"),
    path("backup", views.backups, name="ml_backups"),
    path("export/vault", views.export_vault_view, name="ml_export_vault"),
    path("export/markdown", views.export_markdown_view, name="ml_export_markdown"),
    path("work/<int:work_id>/", views.work_detail, name="ml_work"),
    path("work/<int:work_id>/log", views.log, name="ml_log"),
    path("work/<int:work_id>/rate", views.rate, name="ml_rate"),
    path("diary/", diary_views.diary_page, name="ml_diary"),
    path("videos/", diary_views.videos_page, name="ml_videos"),
    path("rip-queue/", queue_views.rip_queue, name="ml_rip_queue"),
    path("catch-up/", queue_views.catch_up, name="ml_catch_up"),
    path("video/add", views.add_video, name="ml_add_video"),
]
