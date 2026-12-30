from zipfile import BadZipFile

from django import forms
from django.contrib import admin, messages
from django.core.exceptions import PermissionDenied
from django.db.models import Exists, OuterRef
from django.shortcuts import redirect
from django.template.response import TemplateResponse
from django.urls import path, reverse

from core import jalali
from core.access import sees_everything, visible_sections
from ingest.snapshots import KINDS, SnapshotError, import_snapshot

from .models import Agent, Customer, Product, Receivable, SalesLine, SalesOrg, StockItem


class BranchScopedMixin:
    """The admin shows the same sales as the reports (core.access)."""

    section_lookup = "pk"

    def get_queryset(self, request):
        qs = super().get_queryset(request)
        sections = visible_sections(request.user)
        if sections is None:
            return qs
        return qs.filter(**{f"{self.section_lookup}__in": sections})


class ReadOnlyAdmin(admin.ModelAdmin):
    """Warehouse rows come from imports; the admin only lets people look."""

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(SalesOrg)
class SalesOrgAdmin(BranchScopedMixin, ReadOnlyAdmin):
    list_display = ["org", "channel", "section", "target_unit"]
    list_filter = ["org", "channel", "target_unit"]


@admin.register(Product)
class ProductAdmin(ReadOnlyAdmin):
    list_display = ["code", "name", "level0", "level2", "uom", "kind", "is_active", "target_group"]
    list_filter = ["kind", "is_active", "level0", "target_group"]
    search_fields = ["code", "name"]


@admin.register(Customer)
class CustomerAdmin(admin.ModelAdmin):
    list_display = ["code", "name", "since_year", "city", "province"]
    search_fields = ["code", "name"]
    list_filter = ["province"]
    readonly_fields = ["code", "name", "since_year", "city", "last_agent"]

    def get_queryset(self, request):
        qs = super().get_queryset(request)
        sections = visible_sections(request.user)
        if sections is None:
            return qs
        return qs.filter(Exists(SalesLine.objects.filter(customer=OuterRef("pk"), sales_org__in=sections)))

    def has_add_permission(self, request):
        return False


@admin.register(Agent)
class AgentAdmin(ReadOnlyAdmin):
    search_fields = ["name"]


@admin.register(SalesLine)
class SalesLineAdmin(BranchScopedMixin, ReadOnlyAdmin):
    section_lookup = "sales_org"
    list_display = ["line_id", "invoice_no", "jyear", "jmonth", "jday", "product", "customer", "net_ex_tax", "is_return"]
    list_filter = ["is_return", "jyear", "sales_org__org", "sales_org__channel"]
    search_fields = ["line_id", "invoice_no", "customer__name", "product__name"]
    list_select_related = ["product", "customer"]
    show_full_result_count = False


class SnapshotForm(forms.Form):
    file = forms.FileField(label="فایل اکسل (.xlsx)")
    as_of = forms.CharField(label="تاریخ گزارش (شمسی)", help_text="روزی که فایل از سامانه مبدأ گرفته شده، مثل 1405/10/08.")

    def clean_file(self):
        upload = self.cleaned_data["file"]
        if not upload.name.lower().endswith(".xlsx"):
            raise forms.ValidationError("فقط فایل .xlsx پذیرفته می‌شود.")
        return upload

    def clean_as_of(self):
        try:
            day = jalali.parse(self.cleaned_data["as_of"])
        except ValueError:
            raise forms.ValidationError("تاریخ شمسی را به شکل 1405/10/08 بنویسید.")
        if day > jalali.today():
            raise forms.ValidationError("این تاریخ هنوز نرسیده است.")
        return day


def _jalali_column(field, label):
    @admin.display(description=label, ordering=field)
    def column(self, obj):
        day = getattr(obj, field)
        return f"{jalali.parse(day):%Y/%m/%d}" if day else None

    return column


class SnapshotDayFilter(admin.SimpleListFilter):
    """The days that have a file, in the Persian calendar."""

    title = "تاریخ گزارش"
    parameter_name = "day"

    def lookups(self, request, model_admin):
        days = model_admin.get_queryset(request).order_by("-as_of").values_list("as_of", flat=True).distinct()
        return [(day.isoformat(), f"{jalali.parse(day):%Y/%m/%d}") for day in days]

    def queryset(self, request, queryset):
        known = {value for value, _ in self.lookup_choices}
        return queryset.filter(as_of=self.value()) if self.value() in known else queryset


class SnapshotAdmin(ReadOnlyAdmin):
    """The state on one day, loaded from a file (ingest/snapshots.py)."""

    change_list_template = "admin/warehouse/snapshot_list.html"
    kind = ""
    search_fields = ["code", "name"]
    show_full_result_count = False

    def get_queryset(self, request):
        # Not split by branch, so only for people without a limit.
        qs = super().get_queryset(request)
        return qs if sees_everything(request.user) else qs.none()

    def _may_import(self, request):
        return request.user.has_perm(f"warehouse.add_{self.opts.model_name}")

    @property
    def import_url_name(self):
        return f"warehouse_{self.opts.model_name}_import"

    def get_urls(self):
        return [path("import/", self.admin_site.admin_view(self.import_view), name=self.import_url_name), *super().get_urls()]

    def changelist_view(self, request, extra_context=None):
        url = reverse(f"admin:{self.import_url_name}") if self._may_import(request) else None
        return super().changelist_view(request, {**(extra_context or {}), "import_url": url})

    def import_view(self, request):
        if not self._may_import(request):
            raise PermissionDenied
        form = SnapshotForm(request.POST or None, request.FILES or None, initial={"as_of": f"{jalali.today():%Y/%m/%d}"})
        errors = []
        if request.method == "POST" and form.is_valid():
            day = form.cleaned_data["as_of"]
            try:
                result = import_snapshot(self.kind, form.cleaned_data["file"], day.togregorian())
            except SnapshotError as exc:
                errors = exc.errors
            except (BadZipFile, KeyError, ValueError):
                errors = ["فایل خوانده نشد. آن را در اکسل با قالب .xlsx ذخیره کنید و دوباره بفرستید."]
            else:
                text = f"{result.loaded} ردیف برای {day:%Y/%m/%d} بارگذاری شد."
                if result.replaced:
                    text += f" {result.replaced} ردیف قبلی همان روز جایگزین شد."
                messages.success(request, text)
                return redirect(reverse(f"admin:warehouse_{self.opts.model_name}_changelist"))
        return TemplateResponse(request, "admin/warehouse/snapshot_import.html", {
            **self.admin_site.each_context(request), "title": f"بارگذاری {self.opts.verbose_name} از اکسل",
            "form": form, "import_errors": errors, "opts": self.opts,
            "required": [c.source for c in KINDS[self.kind].columns if c.required],
            "optional": [c.source for c in KINDS[self.kind].columns if not c.required],
        })


@admin.register(Receivable)
class ReceivableAdmin(SnapshotAdmin):
    kind = "receivables"
    list_display = ["name", "code", "balance", "agent", "day"]
    list_filter = [SnapshotDayFilter]
    day = _jalali_column("as_of", "مانده در تاریخ")


@admin.register(StockItem)
class StockItemAdmin(SnapshotAdmin):
    kind = "stock"
    list_display = ["name", "code", "qty", "uom", "value", "sold", "arrived", "day"]
    list_filter = [SnapshotDayFilter, "level1", "level2"]
    day = _jalali_column("as_of", "موجودی در تاریخ")
    sold = _jalali_column("last_sale", "آخرین فروش")
    arrived = _jalali_column("last_in", "آخرین ورود")
