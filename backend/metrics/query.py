"""Query the warehouse: filters, periods, grouping and year-on-year comparison."""

from dataclasses import dataclass

from django.db.models import Max

from core import jalali
from core.access import visible_sections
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

# Which filter parameters (and key fields) narrow the data to one breakdown row.
_ORG, _CHANNEL, _SECTION = (
    ("org", "sales_org__org"), ("channel", "sales_org__channel"), ("section", "sales_org__section"),
)
DRILL_FILTER = {
    "org": [_ORG],
    "channel": [_CHANNEL],
    # Sections of different channels share names, so a section needs its channel.
    "section": [_CHANNEL, _SECTION],
    "sales_org": [_ORG, _CHANNEL, _SECTION],
    "target_unit": [("target_unit", "sales_org__target_unit_id")],
    "product_group": [("product_group", "product__target_group_id")],
    "level0": [("level0", "product__level0")],
    "level1": [("level1", "product__level1")],
    "level2": [("level2", "product__level2")],
    "level3": [("level3", "product__level3")],
    "level4": [("level4", "product__level4")],
    "product": [("product", "product__code")],
    "agent": [("agent", "agent__name")],
    "customer": [("customer", "customer__code")],
    "city": [("city", "city")],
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
        if name not in DRILL_FILTER:
            return None
        for parameter, field in DRILL_FILTER[name]:
            if key.get(field) in (None, ""):
                return None
            out[parameter] = key[field]
    return out


@dataclass(frozen=True)
class Period:
    start: object  # jdatetime.date
    end: object

    def gregorian(self):
        return self.start.togregorian(), self.end.togregorian()

    def previous_year(self):
        return Period(*jalali.previous_year_range(self.start, self.end))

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


def values_of(raw):
    if raw is None or raw == "":
        return []
    if isinstance(raw, (list, tuple)):
        return [str(v) for v in raw if str(v) != ""]
    return [v for v in str(raw).split(",") if v != ""]


def scoped_lines(user):
    """The invoice lines a user may see; every query starts here."""
    sections = visible_sections(user)
    return SalesLine.objects.all() if sections is None else SalesLine.objects.filter(sales_org__in=sections)


def apply_filters(qs, params):
    kind = params.get("kind", "product")
    if kind in ("product", "service"):
        qs = qs.filter(product__kind=kind)
    for key, lookup in FILTER_FIELDS.items():
        values = values_of(params.get(key))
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


def _a_year_later(key):
    return {k: v + 1 if k == "jyear" and v is not None else v for k, v in key.items()}


def breakdown(user, params, metric_names, group_by):
    """Rows of one breakdown with last year's values beside them.

    A customer or agent that sold last year but not in this period still gets
    a row: losing it is exactly what the comparison should show.
    """
    period = resolve_period(params)
    rows = compute(metric_names, lines(user, params, period), group_by=group_by)
    before = compute(metric_names, lines(user, params, period.previous_year()), group_by=group_by)
    previous = {tuple(_a_year_later(r["key"]).values()): r for r in before}
    present = {tuple(r["key"].values()) for r in rows}
    nothing = definitions.values_without_sales(definitions.resolve(metric_names))
    rows += [
        {"key": _a_year_later(r["key"]), "values": dict(nothing)}
        for key, r in previous.items() if key not in present
    ]
    total = compute(metric_names, lines(user, params, period))
    main = metric_names[0]
    for row in rows:
        old = previous.get(tuple(row["key"].values()), {}).get("values", {})
        row["label"] = row_label(row["key"])
        row["filter"] = row_filter(group_by, row["key"])
        row["previous"] = {n: old.get(n) for n in metric_names}
        row["change_pct"] = {n: change_pct(row["values"][n], old.get(n)) for n in metric_names}
        value, whole = row["values"][main], total[main]
        row["share_pct"] = value / whole * 100 if value is not None and whole else None
    rows.sort(key=lambda r: (r["values"][main] or 0, r["previous"][main] or 0), reverse=True)
    return {
        "period": period.as_dict(), "previous_period": period.previous_year().as_dict(), "by": group_by,
        "metrics": metric_names, "total": total, "count": len(rows), "rows": rows,
    }
