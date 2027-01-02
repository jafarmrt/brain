from django.contrib import admin
from django.urls import include, path, re_path

from web.views import app

admin.site.site_header = "تنظیمات و داده — سامانه تحلیل فروش"
admin.site.site_title = "سامانه تحلیل فروش"
admin.site.index_title = "پنل مدیریت"

urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/", include("metrics.urls")),
    path("api/", include("ingest.urls")),
    path("accounts/", include("django.contrib.auth.urls")),
    # Every other address belongs to the single-page front end.
    re_path(r"^(?!api/|admin/|accounts/|static/).*$", app, name="app"),
]
