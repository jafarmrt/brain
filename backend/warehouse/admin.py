from django.contrib import admin
from django.db.models import Exists, OuterRef

from core.access import visible_sections

from .models import Agent, Customer, Product, SalesLine, SalesOrg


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
