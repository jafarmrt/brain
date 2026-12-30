"""Bring stored sales in line with a setting that changed after the import.

Uploaded files are deleted after the import, so a changed service list, unit
factor or alias has to be applied to the rows already in the warehouse.
"""

from django.db import transaction
from django.db.models import F, FloatField
from django.db.models.functions import Cast, Coalesce

from core.models import AccessScope, SiteSettings, UnitOfMeasure

from .models import Agent, Customer, Product, Receivable, SalesLine, SalesOrg, StockItem


def reclassify_services():
    """Set Product.kind again from «سطح صفر»; returns the number changed."""
    services = SiteSettings.load().service_level0_set()
    to_service = Product.objects.filter(kind="product", level0__in=services).update(kind="service")
    to_product = Product.objects.filter(kind="service").exclude(level0__in=services).update(kind="product")
    return to_service + to_product


def recompute_unit(unit):
    """Recompute qty_base of a unit's lines that have no factor of their own.

    Same order of preference as `ingest.pipeline._qty_base`.
    """
    lines = SalesLine.objects.filter(uom=unit, conv_factor__isnull=True)
    if unit.default_factor:
        return lines.update(qty_base=Cast(F("qty"), FloatField()) * unit.default_factor)
    return lines.update(qty_base=Coalesce(F("qty2"), F("qty")))


def _merge_agent(old, new):
    source = Agent.objects.filter(name=old).first()
    changed = Customer.objects.filter(last_agent=old).update(last_agent=new)
    if source is None:
        return changed
    if not Agent.objects.filter(name=new).exists():
        source.name = new
        source.save(update_fields=["name"])
        return changed + source.lines.count()
    changed += source.lines.update(agent=Agent.objects.get(name=new))
    if not source.target_set.exists():  # its targets are left for the admin to move
        source.delete()
    return changed


def _merge_sales_org(field, old, new):
    changed = 0
    for source in SalesOrg.objects.filter(**{field: old}):
        values = {"org": source.org, "channel": source.channel, "section": source.section, field: new}
        existing = SalesOrg.objects.filter(**values).first()
        if existing is None:
            setattr(source, field, new)
            source.save(update_fields=[field])
            changed += source.lines.count()
        else:
            changed += source.lines.update(sales_org=existing)
            source.delete()
    return changed


def _merge_unit(old, new):
    source = UnitOfMeasure.objects.filter(name=old).first()
    if source is None:
        return 0
    target = UnitOfMeasure.objects.filter(name=new).first()
    if target is None:
        source.name = new
        source.save(update_fields=["name"])
        return source.lines.count()
    changed = source.lines.update(uom=target)
    Product.objects.filter(uom=source).update(uom=target)
    source.delete()
    recompute_unit(target)
    return changed


@transaction.atomic
def apply_alias(alias):
    """Replace a raw value already stored by its canonical one; returns rows changed.

    One-way: the original spelling is not kept, so deleting the alias later
    does not bring it back.
    """
    old, new = alias.raw_value, alias.canonical_value
    if not old or not new or old == new:
        return 0
    return _apply_to_snapshots(alias.field, old, new) + _apply_to_sales(alias.field, old, new)


def _apply_to_snapshots(field, old, new):
    """Receivables and stock hold names as text, so they are renamed in place."""
    places = {
        "customer_name": [(Receivable, "name")], "agent": [(Receivable, "agent")],
        "product_name": [(StockItem, "name")], "uom": [(StockItem, "uom")],
        "level": [(StockItem, f"level{i}") for i in range(5)],
    }.get(field, [])
    return sum(model.objects.filter(**{name: old}).update(**{name: new}) for model, name in places)


def _apply_to_sales(field, old, new):
    if field == "agent":
        return _merge_agent(old, new)
    if field in ("org", "channel", "section"):
        return _merge_sales_org(field, old, new)
    if field == "uom":
        return _merge_unit(old, new)
    if field == "customer_name":
        return Customer.objects.filter(name=old).update(name=new)
    if field == "product_name":
        return Product.objects.filter(name=old).update(name=new)
    if field == "level":
        changed = sum(Product.objects.filter(**{f"level{i}": old}).update(**{f"level{i}": new}) for i in range(6))
        reclassify_services()
        return changed
    changed = SalesLine.objects.filter(**{field: old}).update(**{field: new})
    if field == "city":
        changed += Customer.objects.filter(city=old).update(city=new)
    return changed


def settings_that_name(field, value):
    """Where the admin still uses the old spelling of a branch, channel or section."""
    from targets.models import Target, TargetUnitRule

    used = []
    if field in ("org", "channel", "section") and TargetUnitRule.objects.filter(**{field: value}).exists():
        used.append("قاعده‌های واحد هدف")
    if field == "org" and Target.objects.filter(org=value).exists():
        used.append("اهداف فروش")
    if field == "org" and AccessScope.objects.filter(org=value).exists():
        used.append("دسترسی‌های شعبه")
    if field == "agent" and Target.objects.filter(agent__name=value).exists():
        used.append("اهداف فروش")
    return used
