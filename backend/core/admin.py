from django.contrib import admin, messages

from targets.mapping import apply_all as apply_target_mappings
from warehouse import recompute

from .models import AccessScope, SiteSettings, UnitOfMeasure, ValueAlias


@admin.register(SiteSettings)
class SiteSettingsAdmin(admin.ModelAdmin):
    fieldsets = [
        ("خدمات و کالا", {"fields": ["service_level0_values"]}),
        ("اهداف", {"fields": ["target_measure", "pace_warning_pct", "seasonality_history_years",
                              "targets_include_services", "targets_only_in_units",
                              "default_quantity_family"]}),
        ("مشتری", {"fields": ["customer_overdue_factor", "customer_overdue_min_days", "customer_overdue_min_purchases",
                               "customer_rhythm_years", "customer_lost_days"]}),
        ("به‌روزرسانی داده", {"fields": ["refresh_every_hours", "refresh_work_hours_start", "refresh_work_hours_end",
                                         "nightly_refresh_hour", "manual_refresh_min_minutes", "reload_window_days"]}),
        ("کیفیت داده", {"fields": ["cost_coverage_warning_pct", "replace_max_missing_pct", "earliest_year",
                                    "future_days_allowed"]}),
    ]

    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        if "service_level0_values" in form.changed_data:
            changed = recompute.reclassify_services()
            messages.info(request, f"نوع {changed} کالا در داده‌های موجود به‌روز شد (کالا یا خدمات).")

    def has_add_permission(self, request):
        return not SiteSettings.objects.exists()

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(ValueAlias)
class ValueAliasAdmin(admin.ModelAdmin):
    list_display = ["field", "raw_value", "canonical_value"]
    list_filter = ["field"]
    search_fields = ["raw_value", "canonical_value"]

    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        changed = recompute.apply_alias(obj)
        apply_target_mappings()
        messages.info(request, f"این معادل روی داده‌های موجود هم اعمال شد ({changed} مورد). "
                               "حذف معادل، داده قبلی را به املای پیشین برنمی‌گرداند.")
        used = recompute.settings_that_name(obj.field, obj.raw_value)
        if used:
            messages.warning(request, f"«{obj.raw_value}» هنوز در این بخش‌ها به کار رفته و باید دستی به "
                                      f"«{obj.canonical_value}» تغییر کند: " + "، ".join(used))


@admin.register(UnitOfMeasure)
class UnitOfMeasureAdmin(admin.ModelAdmin):
    list_display = ["name", "family", "default_factor", "needs_review"]
    list_editable = ["family", "default_factor", "needs_review"]
    list_filter = ["family", "needs_review"]
    search_fields = ["name"]

    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        if "default_factor" in form.changed_data:
            changed = recompute.recompute_unit(obj)
            messages.info(request, f"مقدار پایه {changed} قلم با واحد «{obj.name}» دوباره حساب شد.")


@admin.register(AccessScope)
class AccessScopeAdmin(admin.ModelAdmin):
    list_display = ["user", "org"]
    list_filter = ["org"]
    search_fields = ["user__username", "org"]
    autocomplete_fields = ["user"]
