from django.urls import path

from . import api

urlpatterns = [
    path("sync/", api.sync_state, name="sync"),
]
