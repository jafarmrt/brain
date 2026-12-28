from zipfile import BadZipFile

from django import forms
from django.contrib import admin, messages
from django.core.exceptions import PermissionDenied
from django.shortcuts import redirect
from django.template.response import TemplateResponse
from django.urls import path, reverse

from .importing import NO_AGENT_CHOICES, TargetImportError, import_targets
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

    def delete_queryset(self, request, queryset):
        super().delete_queryset(request, queryset)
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


class TargetUploadForm(forms.Form):
    file = forms.FileField(label="فایل اکسل هدف‌ها (.xlsx)")
    no_agent = forms.ChoiceField(
        label="ردیف بدون واسط", choices=NO_AGENT_CHOICES, required=False,
        help_text="فقط وقتی مهم است که برای یک بخش هم هدف واسط‌ها در فایل باشد و هم ردیفی بدون واسط.",
    )

    def clean_file(self):
        upload = self.cleaned_data["file"]
        if not upload.name.lower().endswith(".xlsx"):
            raise forms.ValidationError("فقط فایل .xlsx پذیرفته می‌شود.")
        return upload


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

    def get_urls(self):
        return [
            path("import/", self.admin_site.admin_view(self.import_view), name="targets_target_import"),
            *super().get_urls(),
        ]

    def import_view(self, request):
        if not (self.has_add_permission(request) and self.has_change_permission(request)):
            raise PermissionDenied
        form = TargetUploadForm(request.POST or None, request.FILES or None)
        errors = []
        if request.method == "POST" and form.is_valid():
            try:
                result = import_targets(form.cleaned_data["file"], no_agent=form.cleaned_data["no_agent"])
            except TargetImportError as exc:
                errors = exc.errors
            except (BadZipFile, KeyError, ValueError):
                errors = ["فایل خوانده نشد. آن را در اکسل با قالب .xlsx ذخیره کنید و دوباره بفرستید."]
            else:
                messages.success(request, f"{result.created} هدف تازه ثبت شد، {result.updated} هدف به‌روز شد و "
                                          f"{result.unchanged} هدف تغییری نداشت.")
                if result.new_agents:
                    messages.warning(request, "این واسط‌ها هنوز فروشی ندارند و تازه ساخته شدند؛ املایشان را بررسی کنید: "
                                              + "، ".join(result.new_agents))
                if result.not_in_file:
                    messages.info(request, f"{result.not_in_file} هدف دیگر در همین سال‌ها هست که در فایل نبود و دست نخورد.")
                return redirect(reverse("admin:targets_target_changelist"))
        context = {
            **self.admin_site.each_context(request),
            "title": "ورود گروهی هدف‌ها از اکسل",
            "form": form,
            "import_errors": errors,
            "opts": self.model._meta,
        }
        return TemplateResponse(request, "admin/targets/target/import.html", context)
