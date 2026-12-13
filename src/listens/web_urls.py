from django.urls import path

from listens import views

urlpatterns = [
    path("", views.music, name="ml_music"),
    path("artist/", views.artist, name="ml_artist"),
    path("rewind/<int:year>/", views.rewind, name="ml_rewind"),
    path("import", views.import_music, name="ml_import_music"),
]
