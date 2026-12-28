"""Detail views: two-way table, days of a month, and the invoice lines themselves."""

import csv

from django.db.models import Sum

from core import jalali

from . import query

MAX_COLUMNS = 12
MAX_ROWS = 200
WEEKDAYS = ["شنبه", "یکشنبه", "دوشنبه", "سه‌شنبه", "چهارشنبه", "پنجشنبه", "جمعه"]
SIZE = "net_ex_tax"


def _label(name, key):
    if name == "month_of_year":
        return jalali.MONTH_NAMES[key["jmonth"] - 1]
    return query.row_label(key)


def matrix(user, params, metric, by, across):
    """One metric in two directions, e.g. discount by product group and channel.

    Totals are worked out from the invoice lines, not from the cells: the
    average of percentages, or the sum of customers, would be wrong. Rows and
    columns are ordered by sales, so a small row with an odd rate is not first.
    """
    for name in (by, across):
        if name not in query.GROUP_FIELDS:
            raise KeyError(f"گروه‌بندی ناشناخته: {name}")
    if set(query.GROUP_FIELDS[by]) & set(query.GROUP_FIELDS[across]):
        raise KeyError("سطر و ستون جدول باید دو تفکیک مستقل باشند.")
    period = query.resolve_period(params)
    qs = query.lines(user, params, period)
    names = list(dict.fromkeys([metric, SIZE]))
    rows = query.compute(names, qs, group_by=[by])
    columns = query.compute(names, qs, group_by=[across])
    for side in (rows, columns):
        side.sort(key=lambda r: -(r["values"][SIZE] or 0))
    shown = columns[:MAX_COLUMNS]
    if across in ("month_of_year", "year"):
        shown.sort(key=lambda r: list(r["key"].values())[0])
    split = len(query.GROUP_FIELDS[by])
    cells = {}
    for row in query.compute([metric], qs, group_by=[by, across]):
        values = tuple(row["key"].values())
        cells[values[:split], values[split:]] = row["values"][metric]
    return {
        "period": period.as_dict(), "metric": metric, "by": by, "across": across,
        "columns": [{"label": _label(across, c["key"]), "total": c["values"][metric]} for c in shown],
        "hidden_columns": len(columns) - len(shown),
        "total": query.compute([metric], qs)[metric], "count": len(rows),
        "rows": [{
            "label": _label(by, r["key"]), "filter": query.row_filter([by], r["key"]), "total": r["values"][metric],
            "cells": [cells.get((tuple(r["key"].values()), tuple(c["key"].values()))) for c in shown],
        } for r in rows[:MAX_ROWS]],
    }


def daily(user, params):
    """Every day of one Jalali month, days without sales included, and the running total beside last year's."""
    latest = query.latest_data_date()
    year = int(params.get("year") or latest.year)
    month = int(params.get("month") or (latest.month if year == latest.year else 12))
    qs = query.apply_filters(query.scoped_lines(user), params).filter(jmonth=month)
    amounts = {
        (y, d): int(a or 0)
        for y, d, a in qs.filter(jyear__in=[year, year - 1]).values_list("jyear", "jday").annotate(a=Sum(SIZE)).order_by()
    }
    days, running, running_before = [], 0, 0
    last_before = jalali.month_length(year - 1, month)
    known = 0
    for day in range(1, jalali.month_length(year, month) + 1):
        date = jalali.clamp(year, month, day)
        running_before += amounts.get((year - 1, day), 0)
        if day == jalali.month_length(year, month) and last_before > day:  # 30 Esfand of a leap year before
            running_before += amounts.get((year - 1, last_before), 0)
        future = date > latest
        if not future:
            running += amounts.get((year, day), 0)
            known = day
        days.append({
            "day": day, "weekday": WEEKDAYS[date.weekday()],
            "value": None if future else amounts.get((year, day), 0),
            "running": None if future else running, "running_previous": running_before,
        })
    to_date = days[known - 1] if known else None
    return {
        "year": year, "month": month, "days": days, "to_day": known,
        "total": to_date["running"] if to_date else None,
        "previous": to_date["running_previous"] if to_date else None,
        "change_pct": query.change_pct(to_date["running"], to_date["running_previous"]) if to_date else None,
        "previous_full": running_before,
    }


# Header, field path, kind of value (text, number or rial). Unit cost is left out: it is
# recorded for few lines, and margins have their own coverage warning.
LINE_COLUMNS = [
    ("date", "تاریخ", None, "date"),
    ("invoice_no", "شماره فاکتور", "invoice_no", "text"),
    ("doc", "نوع سند", None, "text"),
    ("customer", "مشتری", "customer__name", "text"),
    ("product", "کالا", "product__name", "text"),
    ("qty", "مقدار", "qty", "number"),
    ("uom", "واحد سنجش", "uom__name", "text"),
    ("net_ex_tax", "خالص بدون مالیات", "net_ex_tax", "rial"),
    ("unit_price", "فی", "unit_price", "rial"),
    ("gross", "ناخالص ریالی", "gross", "rial"),
    ("deductions", "کسورات", "deductions", "rial"),
    ("agent", "واسط فروش", "agent__name", "text"),
]
EXPORT_ONLY = [
    ("net", "خالص ریالی", "net", "rial"),
    ("additions", "اضافات", "additions", "rial"),
    ("qty_base", "مقدار به واحد پایه", "qty_base", "number"),
    ("customer_code", "کد مشتری", "customer__code", "text"),
    ("city", "شهر", "city", "text"),
    ("product_code", "کد کالا", "product__code", "text"),
    ("level0", "سطح صفر", "product__level0", "text"),
    ("level1", "سطح یک", "product__level1", "text"),
    ("level2", "سطح دو", "product__level2", "text"),
    ("level3", "سطح سه", "product__level3", "text"),
    ("level4", "سطح چهار", "product__level4", "text"),
    ("org", "سازمان فروش", "sales_org__org", "text"),
    ("channel", "کانال فروش", "sales_org__channel", "text"),
    ("section", "بخش فروش", "sales_org__section", "text"),
    ("warehouse", "انبار", "warehouse", "text"),
]
ORDER = ["-date", "-invoice_no", "id"]


def _line_rows(qs, columns):
    fields = ["jyear", "jmonth", "jday", "is_return"] + [c[2] for c in columns if c[2]]
    for row in qs.order_by(*ORDER).values(*fields).iterator(chunk_size=2000):
        out = []
        for name, _label_text, field, kind in columns:
            if name == "date":
                value = f"{row['jyear']}/{row['jmonth']:02d}/{row['jday']:02d}"
            elif name == "doc":
                value = "برگشتی" if row["is_return"] else "فروش"
            else:
                value = row[field]
            out.append(float(value) if kind == "number" and value is not None else value)
        yield out


def line_query(user, params):
    period = query.resolve_period(params)
    qs = query.lines(user, params, period)
    if params.get("invoice"):
        qs = qs.filter(invoice_no=params["invoice"].strip())
    return period, qs


def line_page(user, params, page, size):
    period, qs = line_query(user, params)
    offset = (page - 1) * size
    ids = list(qs.order_by(*ORDER).values_list("id", flat=True)[offset:offset + size])
    return {
        "period": period.as_dict(), "count": qs.count(), "page": page, "page_size": size,
        "total": query.compute([SIZE], qs)[SIZE],
        "columns": [{"name": n, "label": label, "kind": kind} for n, label, _f, kind in LINE_COLUMNS],
        "rows": list(_line_rows(qs.model.objects.filter(id__in=ids), LINE_COLUMNS)),
    }


class _Echo:
    def write(self, value):
        return value


def _safe(value):
    """Names come from people; a spreadsheet must not run one that starts like a formula."""
    if isinstance(value, str) and value[:1] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + value
    return value


def export_csv(user, params):
    """All lines of the selection as CSV text, one piece at a time."""
    _period, qs = line_query(user, params)
    columns = LINE_COLUMNS + EXPORT_ONLY
    writer = csv.writer(_Echo())
    yield "\ufeff" + writer.writerow([c[1] for c in columns])  # BOM: Excel then reads Persian correctly
    for row in _line_rows(qs, columns):
        yield writer.writerow([_safe(v) for v in row])
