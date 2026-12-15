from django.urls import path

from listens import api

urlpatterns = [
    path("validate-token", api.validate_token),
    path("submit-listens", api.submit_listens),
    path("user/<str:username>/playing-now", api.playing_now),
]
