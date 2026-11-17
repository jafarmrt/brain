from django.contrib import admin
from django.urls import include, path

admin.site.site_header = "تنظیمات و داده — سامانه تحلیل فروش"
admin.site.site_title = "سامانه تحلیل فروش"
admin.site.index_title = "پنل مدیریت"

urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/", include("metrics.urls")),
]
