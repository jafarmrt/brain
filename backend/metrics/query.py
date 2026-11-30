"""Query the warehouse: filters, periods, grouping and year-on-year comparison."""

from dataclasses import dataclass

from django.db.models import Max

from core import jalali
from core.models import allowed_orgs
from warehouse.models import SalesLine

from . import definitions

FILTER_FIELDS = {
    "org": "sales_org__org",
    "channel": "sales_org__channel",
    "section": "sales_org__section",
    "target_unit": "sales_org__target_unit_id",
    "product_group": "product__target_group_id",
    "level0": "product__level0",
    "level1": "product__level1",
    "level2": "product__level2",
    "level3": "product__level3",
    "level4": "product__level4",
    "agent": "agent__name",
    "customer": "customer__code",
    "city": "city",
    "product": "product__code",
}

GROUP_FIELDS = {
    "org": ["sales_org__org"],
    "channel": ["sales_org__channel"],
    "section": ["sales_org__channel", "sales_org__section"],
    "sales_org": ["sales_org__org", "sales_org__channel", "sales_org__section"],
    "target_unit": ["sales_org__target_unit_id", "sales_org__target_unit__name"],
    "product_group": ["product__target_group_id", "product__target_group__name"],
    "kind": ["product__kind"],
    "level0": ["product__level0"],
    "level1": ["product__level1"],
    "level2": ["product__level2"],
    "level3": ["product__level3"],
    "level4": ["product__level4"],
    "product": ["product__code", "product__name"],
    "agent": ["agent__name"],
    "customer": ["customer__code", "customer__name"],
    "customer_since": ["customer__since_year"],
    "city": ["city"],
    "province": ["customer__province"],
    "year": ["jyear"],
    "month": ["jyear", "jmonth"],
    "month_of_year": ["jmonth"],
}

# Which filter parameter (and key field) narrows the data to one breakdown row.
DRILL_FILTER = {
    "org": ("org", "sales_org__org"),
    "channel": ("channel", "sales_org__channel"),
    "section": ("section", "sales_org__section"),
    "target_unit": ("target_unit", "sales_org__target_unit_id"),
    "product_group": ("product_group", "product__target_group_id"),
    "level0": ("level0", "product__level0"),
    "level1": ("level1", "product__level1"),
    "level2": ("level2", "product__level2"),
    "level3": ("level3", "product__level3"),
    "level4": ("level4", "product__level4"),
    "product": ("product", "product__code"),
    "agent": ("agent", "agent__name"),
    "customer": ("customer", "customer__code"),
    "city": ("city", "city"),
}
UNKNOWN_LABEL = "نامشخص"


def row_label(key):
    """Human label of a breakdown row: names only, never ids or codes."""
    parts = []
    for field, value in key.items():
        if field.endswith("_id") or field.endswith("__code"):
            continue
        parts.append(UNKNOWN_LABEL if value in (None, "") else str(value))
    return " / ".join(parts) or UNKNOWN_LABEL


def row_filter(group_by, key):
    """Filter parameters that select exactly this row (for drill-down)."""
    out = {}
    for name in group_by:
        drill = DRILL_FILTER.get(name)
        if drill is None or key.get(drill[1]) in (None, ""):
            return None
        out[drill[0]] = key[drill[1]]
    return out


@dataclass(frozen=True)
class Period:
    start: object  # jdatetime.date
    end: object

    def gregorian(self):
        return self.start.togregorian(), self.end.togregorian()

    def previous_year(self):
        return Period(
            jalali.clamp(self.start.year - 1, self.start.month, self.start.day),
            jalali.clamp(self.end.year - 1, self.end.month, self.end.day),
        )

    def as_dict(self):
        return {"from": self.start.strftime("%Y/%m/%d"), "to": self.end.strftime("%Y/%m/%d")}


def latest_data_date():
    latest = SalesLine.objects.aggregate(d=Max("date"))["d"]
    return jalali.parse(latest) if latest else jalali.today()


def resolve_period(params, latest=None):
    """Period from `from`/`to`, or `year` (+ `month`); default: this year to date.

    A year that is still running ends at the latest data date, so comparing it
    with the same period last year is fair.
    """
    latest = latest or latest_data_date()
    if params.get("from") and params.get("to"):
        return Period(jalali.parse(params["from"]), jalali.parse(params["to"]))
    year = int(params.get("year") or latest.year)
    if params.get("month"):
        month = int(params["month"])
        start = jalali.clamp(year, month, 1)
        end = jalali.clamp(year, month, jalali.month_length(year, month))
    else:
        start = jalali.clamp(year, 1, 1)
        end = jalali.clamp(year, 12, jalali.month_length(year, 12))
    if start <= latest < end:
        end = latest
    return Period(start, end)


def _values(raw):
    if raw is None or raw == "":
        return []
    if isinstance(raw, (list, tuple)):
        return [str(v) for v in raw if str(v) != ""]
    return [v for v in str(raw).split(",") if v != ""]


def scoped_lines(user):
    qs = SalesLine.objects.all()
    if user is not None:
        orgs = allowed_orgs(user)
        if orgs is not None:
            qs = qs.filter(sales_org__org__in=orgs)
    return qs


def apply_filters(qs, params):
    kind = params.get("kind", "product")
    if kind in ("product", "service"):
        qs = qs.filter(product__kind=kind)
    for key, lookup in FILTER_FIELDS.items():
        values = _values(params.get(key))
        if values:
            qs = qs.filter(**{f"{lookup}__in": values})
    if params.get("active") in ("1", "0", "true", "false"):
        qs = qs.filter(product__is_active=params["active"] in ("1", "true"))
    return qs


def lines(user, params, period):
    qs = apply_filters(scoped_lines(user), params)
    return qs.filter(date__range=period.gregorian())


def compute(metric_names, qs, group_by=None):
    metrics = definitions.resolve(metric_names)
    aggregates = definitions.aggregates_for(metrics)
    if not group_by:
        return definitions.finish(metrics, qs.aggregate(**aggregates))
    keys = []
    for name in group_by:
        if name not in GROUP_FIELDS:
            raise KeyError(f"گروه‌بندی ناشناخته: {name}")
        keys += GROUP_FIELDS[name]
    rows = qs.values(*keys).annotate(**aggregates).order_by(*keys)
    out = []
    for row in rows:
        out.append({"key": {k: row[k] for k in keys}, "values": definitions.finish(metrics, row)})
    return out


def change_pct(current, previous):
    if current is None or previous in (None, 0):
        return None
    return (float(current) - float(previous)) / abs(float(previous)) * 100


def kpis(user, params, metric_names):
    period = resolve_period(params)
    previous = period.previous_year()
    current_values = compute(metric_names, lines(user, params, period))
    previous_values = compute(metric_names, lines(user, params, previous))
    return {
        "period": period.as_dict(),
        "previous_period": previous.as_dict(),
        "values": {
            name: {
                "value": current_values[name],
                "previous": previous_values[name],
                "change_pct": change_pct(current_values[name], previous_values[name]),
            }
            for name in metric_names
        },
    }
