from django.urls import path

from listens import api

urlpatterns = [
    path("validate-token", api.validate_token),
    path("submit-listens", api.submit_listens),
]
