from django.contrib import admin

from .models import AccessScope, SiteSettings, UnitOfMeasure, ValueAlias


@admin.register(SiteSettings)
class SiteSettingsAdmin(admin.ModelAdmin):
    fieldsets = [
        ("خدمات و کالا", {"fields": ["service_level0_values"]}),
        ("اهداف", {"fields": ["target_measure", "pace_warning_pct", "seasonality_history_years",
                              "targets_include_services", "default_quantity_family"]}),
        ("به‌روزرسانی داده", {"fields": ["refresh_every_hours", "refresh_work_hours_start", "refresh_work_hours_end",
                                         "nightly_refresh_hour", "manual_refresh_min_minutes", "reload_window_days"]}),
        ("کیفیت داده", {"fields": ["cost_coverage_warning_pct"]}),
    ]

    def has_add_permission(self, request):
        return not SiteSettings.objects.exists()

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(ValueAlias)
class ValueAliasAdmin(admin.ModelAdmin):
    list_display = ["field", "raw_value", "canonical_value"]
    list_filter = ["field"]
    search_fields = ["raw_value", "canonical_value"]


@admin.register(UnitOfMeasure)
class UnitOfMeasureAdmin(admin.ModelAdmin):
    list_display = ["name", "family", "default_factor", "needs_review"]
    list_editable = ["family", "default_factor", "needs_review"]
    list_filter = ["family", "needs_review"]
    search_fields = ["name"]


@admin.register(AccessScope)
class AccessScopeAdmin(admin.ModelAdmin):
    list_display = ["user", "org"]
    list_filter = ["org"]
    search_fields = ["user__username", "org"]
    autocomplete_fields = ["user"]
