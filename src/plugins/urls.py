from django.urls import path

from plugins import views

urlpatterns = [path("", views.plugin_list, name="ml_plugins")]
