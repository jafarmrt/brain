"""Apply the admin-defined rules to the dimensions.

Rules are checked in the order of their unit/group (`order`, then id); the
first match wins. The result is stored on the small dimension tables, so
re-running after a rule change is instant even with millions of sales lines.
"""

from warehouse.models import Product, SalesOrg

from .models import ProductGroupRule, TargetUnitRule


def apply_unit_rules():
    rules = list(
        TargetUnitRule.objects.filter(unit__is_active=True)
        .select_related("unit").order_by("unit__order", "unit__id", "id")
    )
    changed = []
    for sales_org in SalesOrg.objects.all():
        unit = next((rule.unit for rule in rules if rule.matches(sales_org)), None)
        if sales_org.target_unit_id != (unit.id if unit else None):
            sales_org.target_unit = unit
            changed.append(sales_org)
    SalesOrg.objects.bulk_update(changed, ["target_unit"])
    return len(changed)


def apply_group_rules():
    rules = list(
        ProductGroupRule.objects.filter(group__is_active=True)
        .select_related("group").order_by("group__order", "group__id", "id")
    )
    changed = []
    for product in Product.objects.all():
        group = next((rule.group for rule in rules if rule.matches(product)), None)
        if product.target_group_id != (group.id if group else None):
            product.target_group = group
            changed.append(product)
    Product.objects.bulk_update(changed, ["target_group"], batch_size=2000)
    return len(changed)


def apply_all():
    return apply_unit_rules(), apply_group_rules()
