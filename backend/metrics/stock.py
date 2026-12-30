"""Stock that does not sell: how much money is in it, where, and since when."""

from collections import defaultdict

from django.db.models import Max

from core.access import sees_everything
from core.models import SiteSettings
from warehouse.models import StockItem

from . import definitions, query
from .customers import date_text

STATUSES = {s.name: s for s in definitions.STOCK_STATUSES}
LEVELS = ["level0", "level1", "level2", "level3", "level4"]
SPLITS = ["level2", "level3", "level4"]  # the table by group goes one level down with every click


def status_of(item, settings):
    idle = (item.as_of - item.last_sale).days if item.last_sale else None
    if idle is not None and idle <= settings.stock_stale_days:
        return "moving"
    if item.last_in and (item.as_of - item.last_in).days <= settings.stock_stale_days:
        return "arrived"
    if idle is None:
        return "never"
    return "dead" if idle > settings.stock_dead_days else "slow"


def overview(user, params, status=None):
    """Value and number of products per status and per group, and the products themselves."""
    if status and status not in STATUSES:
        raise KeyError(f"وضعیت ناشناخته: {status}")
    # Stock is not split by branch, so there is no part of it a limited person may see.
    if not sees_everything(user):
        return {"as_of": None, "limited": True}
    as_of = StockItem.objects.aggregate(d=Max("as_of"))["d"]
    if as_of is None:
        return {"as_of": None, "limited": False}
    settings = SiteSettings.load()
    items = list(StockItem.objects.filter(as_of=as_of))
    statuses = {i.pk: status_of(i, settings) for i in items}
    # A list without a single product that sells is a list of slow stock, not the whole warehouse.
    whole = any(statuses[i.pk] == "moving" for i in items if i.qty > 0)
    for level in LEVELS:
        wanted = query.values_of(params.get(level))
        if wanted:
            items = [i for i in items if getattr(i, level) in wanted]
    empty = sum(i.qty <= 0 for i in items)
    items = [i for i in items if i.qty > 0]
    total = sum(i.value or 0 for i in items)

    per_status = defaultdict(lambda: {"count": 0, "value": 0})
    by = next((level for level in SPLITS if not params.get(level)), SPLITS[-1])
    groups = defaultdict(lambda: {"count": 0, "value": 0, "idle_value": 0})
    for i in items:
        name = statuses[i.pk]
        per_status[name]["count"] += 1
        per_status[name]["value"] += i.value or 0
        if status and name != status:
            continue
        group = groups[getattr(i, by)]
        group["count"] += 1
        group["value"] += i.value or 0
        group["idle_value"] += (i.value or 0) if STATUSES[name].idle else 0
    idle = [per_status[s.name] for s in definitions.STOCK_STATUSES if s.idle]
    rows = [{
        "code": i.code, "name": i.name, "spec": i.spec, "group": i.level2 or i.level1, "brand": i.level3,
        "status": statuses[i.pk], "qty": float(i.qty), "uom": i.uom,
        "qty_before": None if i.qty_before is None else float(i.qty_before), "value": i.value or None,
        "last_sale": date_text(i.last_sale), "last_in": date_text(i.last_in),
        "days_since_sale": (as_of - i.last_sale).days if i.last_sale else None,
    } for i in items if not status or statuses[i.pk] == status]
    rows.sort(key=lambda r: (-(r["value"] or 0), r["name"]))
    return {
        "as_of": date_text(as_of), "limited": False, "whole": whole, "status": status,
        "rules": {"stale_days": settings.stock_stale_days, "dead_days": settings.stock_dead_days},
        "value": total, "products": len(items), "empty": empty, "without_value": sum(not i.value for i in items),
        "idle": {"count": sum(s["count"] for s in idle), "value": sum(s["value"] for s in idle),
                 "pct": 100 * sum(s["value"] for s in idle) / total if total else None},
        "statuses": [{**s.as_dict(), **per_status[s.name]} for s in definitions.STOCK_STATUSES],
        "by": by, "groups": sorted(
            ({"label": g or query.UNKNOWN_LABEL, "filter": {by: g} if g else None, **v} for g, v in groups.items()),
            key=lambda r: (-r["value"], -r["count"], r["label"]),
        ),
        "count": len(rows), "rows": rows,
    }
