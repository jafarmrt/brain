from django.urls import path

from . import api

urlpatterns = [
    path("me/", api.me, name="me"),
    path("metrics/", api.metric_catalogue, name="metric-catalogue"),
    path("filters/", api.filter_options, name="filter-options"),
    path("kpis/", api.kpis, name="kpis"),
    path("breakdown/", api.breakdown, name="breakdown"),
    path("timeseries/", api.timeseries, name="timeseries"),
    path("daily/", api.daily_sales, name="daily"),
    path("matrix/", api.sales_matrix, name="matrix"),
    path("drivers/", api.sales_drivers, name="drivers"),
    path("movers/", api.sales_movers, name="movers"),
    path("customers/", api.customer_overview, name="customers"),
    path("customers/<path:code>/", api.customer_profile, name="customer-profile"),
    path("rfm/", api.customer_rfm, name="rfm"),
    path("receivables/", api.receivables_overview, name="receivables"),
    path("stock/", api.stock_overview, name="stock"),
    path("lines/", api.invoice_lines, name="lines"),
    path("lines.csv", api.invoice_lines_csv, name="lines-csv"),
    path("targets/progress/", api.target_progress, name="target-progress"),
    path("targets/grid/", api.target_grid, name="target-grid"),
    path("targets/report/", api.target_report, name="target-report"),
    path("targets/attainment/", api.target_attainment, name="target-attainment"),
    path("data-quality/", api.data_quality, name="data-quality"),
]
