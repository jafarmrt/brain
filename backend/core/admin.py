from django import forms
from django.contrib import admin, messages
from django.contrib.auth import get_user_model
from django.contrib.auth.admin import UserAdmin

from targets.mapping import apply_all as apply_target_mappings
from warehouse import recompute
from warehouse.models import SalesOrg

from .access import PAGES, access_of, visible_pages
from .models import AccessScope, SiteSettings, UnitOfMeasure, UserAccess, ValueAlias


@admin.register(SiteSettings)
class SiteSettingsAdmin(admin.ModelAdmin):
    fieldsets = [
        ("خدمات و کالا", {"fields": ["service_level0_values"]}),
        ("اهداف", {"fields": ["target_measure", "pace_warning_pct", "seasonality_history_years",
                              "targets_include_services", "targets_only_in_units",
                              "default_quantity_family"]}),
        ("مشتری", {"fields": ["customer_overdue_factor", "customer_overdue_min_days", "customer_overdue_min_purchases",
                               "customer_rhythm_years", "customer_lost_days", "rfm_method", "rfm_years"]}),
        ("مطالبات و موجودی", {"fields": ["receivable_old_days", "stock_stale_days", "stock_dead_days"]}),
        ("به‌روزرسانی داده", {"fields": ["refresh_every_hours", "refresh_work_hours_start", "refresh_work_hours_end",
                                         "nightly_refresh_hour", "manual_refresh_min_minutes", "reload_window_days",
                                         "full_reload_every_days"]}),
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


class UserAccessForm(forms.ModelForm):
    branches = forms.MultipleChoiceField(
        label="شعبه‌ها", required=False, widget=forms.CheckboxSelectMultiple,
        help_text="همه فروش این شعبه‌ها. شعبه‌ها از داده فروش خوانده می‌شوند.",
    )
    pages = forms.MultipleChoiceField(
        label="صفحه‌ها", required=False, widget=forms.CheckboxSelectMultiple,
        choices=[(page.key, page.label) for page in PAGES],
        help_text="صفحه‌ای که تیک ندارد، نه در منو دیده می‌شود و نه خلاصه‌اش در صفحه‌های دیگر. ریز فاکتورها در «تحلیل جزئیات» است.",
    )

    class Meta:
        model = UserAccess
        fields = ["all_data", "branches", "units", "company_target", "pages"]
        widgets = {"units": forms.CheckboxSelectMultiple}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        current = set()
        if self.instance.pk:
            current = set(self.instance.user.access_scopes.values_list("org", flat=True))
        known = set(SalesOrg.objects.values_list("org", flat=True))
        self.fields["branches"].choices = [(org, org) for org in sorted(known | current)]
        self.initial["branches"] = sorted(current)
        self.fields["units"].widget.can_add_related = False  # units are defined on their own page

    def _save_m2m(self):
        super()._save_m2m()
        user = self.instance.user
        chosen = set(self.cleaned_data["branches"])
        user.access_scopes.exclude(org__in=chosen).delete()
        for org in chosen - set(user.access_scopes.values_list("org", flat=True)):
            AccessScope.objects.create(user=user, org=org)


class UserAccessInline(admin.StackedInline):
    model = UserAccess
    form = UserAccessForm
    can_delete = False
    min_num = max_num = 1
    fieldsets = [
        ("کدام داده‌ها؟", {"fields": ["all_data", "branches", "units"]}),
        ("هدف کل شرکت", {"fields": ["company_target"]}),
        ("کدام صفحه‌ها؟", {"fields": ["pages"]}),
    ]


admin.site.unregister(get_user_model())


@admin.register(get_user_model())
class PersonAdmin(UserAdmin):
    """Django's user page, plus what the person sees in the reports."""

    list_display = ["username", "full_name", "data", "company_target", "pages", "is_active"]
    list_filter = ["is_active", "is_superuser"]
    fieldsets = [
        (None, {"fields": ["username", "password", "first_name", "last_name", "email"]}),
        ("نوع کاربر", {
            "fields": ["is_active", "is_staff", "is_superuser"],
            "description": "«ابرکاربر» مدیر سامانه است و همه داده‌ها و صفحه‌ها را می‌بیند. برای محدود کردن دید یک نفر، "
                           "این تیک را بردارید و ذخیره کنید تا بخش «دسترسی در گزارش‌ها» باز شود.",
        }),
        ("اجازه‌های پنل مدیریت", {"fields": ["groups", "user_permissions"], "classes": ["collapse"]}),
        ("تاریخ‌ها", {"fields": ["last_login", "date_joined"], "classes": ["collapse"]}),
    ]

    def get_inlines(self, request, obj):
        return [UserAccessInline] if obj and not obj.is_superuser else []

    def get_queryset(self, request):
        return super().get_queryset(request).select_related("access").prefetch_related("access__units", "access_scopes")

    @admin.display(description="نام")
    def full_name(self, user):
        return user.get_full_name()

    @admin.display(description="داده")
    def data(self, user):
        access = access_of(user)
        if user.is_superuser or access.all_data:
            return "همه"
        units = access.units.all() if access.pk else []
        return "، ".join([*(s.org for s in user.access_scopes.all()), *(u.name for u in units)]) or "هیچ"

    @admin.display(description="هدف کل شرکت", boolean=True)
    def company_target(self, user):
        access = access_of(user)
        return user.is_superuser or access.all_data or access.company_target

    @admin.display(description="صفحه‌ها")
    def pages(self, user):
        seen = visible_pages(user)
        return "همه" if len(seen) == len(PAGES) else "، ".join(p.label for p in PAGES if p.key in seen) or "هیچ"
