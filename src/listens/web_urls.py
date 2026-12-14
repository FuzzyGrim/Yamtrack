from django.urls import path

from listens import views

urlpatterns = [
    path("<str:username>/music", views.music, name="ml_music"),
    path("<str:username>/music/artist", views.artist, name="ml_artist"),
    path("<str:username>/music/rewind/<int:year>", views.rewind, name="ml_rewind"),
    path("<str:username>/music/import", views.import_music, name="ml_import_music"),
    path("<str:username>/music/add", views.add_listen, name="ml_add_listen"),
    path("ml/music/", views.legacy_music),
]
