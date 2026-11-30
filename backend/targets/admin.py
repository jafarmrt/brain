from django.contrib import admin, messages

from .mapping import apply_all
from .models import ProductGroup, ProductGroupRule, Target, TargetUnit, TargetUnitRule


class MappingAdminMixin:
    """Re-apply the rules after any change so reports follow immediately."""

    def _reapply(self, request):
        units, groups = apply_all()
        if units or groups:
            messages.info(request, f"نگاشت به‌روز شد: {units} ساختار فروش و {groups} کالا.")

    def save_related(self, request, form, formsets, change):
        super().save_related(request, form, formsets, change)
        self._reapply(request)

    def delete_model(self, request, obj):
        super().delete_model(request, obj)
        self._reapply(request)


class TargetUnitRuleInline(admin.TabularInline):
    model = TargetUnitRule
    extra = 1


@admin.register(TargetUnit)
class TargetUnitAdmin(MappingAdminMixin, admin.ModelAdmin):
    list_display = ["name", "order", "is_active", "rule_summary"]
    list_editable = ["order", "is_active"]
    inlines = [TargetUnitRuleInline]

    @admin.display(description="قاعده‌ها")
    def rule_summary(self, obj):
        return "؛ ".join(str(r) for r in obj.rules.all()) or "—"


class ProductGroupRuleInline(admin.TabularInline):
    model = ProductGroupRule
    extra = 1


@admin.register(ProductGroup)
class ProductGroupAdmin(MappingAdminMixin, admin.ModelAdmin):
    list_display = ["name", "order", "unit_family", "is_active", "rule_summary"]
    list_editable = ["order", "is_active"]
    inlines = [ProductGroupRuleInline]

    @admin.display(description="قاعده‌ها")
    def rule_summary(self, obj):
        return "؛ ".join(str(r) for r in obj.rules.all()) or "—"


@admin.register(Target)
class TargetAdmin(admin.ModelAdmin):
    list_display = ["year", "month", "target_unit", "product_group", "org", "agent", "amount", "quantity"]
    list_filter = ["year", "month", "target_unit", "product_group", "org"]
    autocomplete_fields = ["agent"]
    fieldsets = [
        ("دوره", {"fields": ["year", "month"]}),
        ("برای چه کسی یا چه بخشی؟ (همه خالی = کل شرکت)", {"fields": ["target_unit", "product_group", "org", "agent"]}),
        ("هدف", {"fields": ["amount", "quantity"]}),
    ]
