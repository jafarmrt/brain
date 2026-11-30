from django.urls import path

from . import api

urlpatterns = [
    path("me/", api.me, name="me"),
    path("metrics/", api.metric_catalogue, name="metric-catalogue"),
    path("filters/", api.filter_options, name="filter-options"),
    path("kpis/", api.kpis, name="kpis"),
    path("breakdown/", api.breakdown, name="breakdown"),
    path("timeseries/", api.timeseries, name="timeseries"),
    path("targets/attainment/", api.target_attainment, name="target-attainment"),
    path("data-quality/", api.data_quality, name="data-quality"),
]
