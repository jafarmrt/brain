"""Why sales changed against the same period last year.

`explain` splits the change into quantity, mix, price and products that came or
went; `movers` lists who and what gained or lost the most, in rials. Ranking by
rials and not by percent keeps a tiny customer that doubled off the top.
"""

from collections import defaultdict

from django.db.models import Sum

from . import definitions, query

METRIC = "net_ex_tax"
PRODUCT_FIELDS = ["product__target_group_id", "product__target_group__name", "product__level0", "product__level1",
                  "product__level2", "product__level3", "product__level4"]
# What counts as "the same thing" in both years. Codes of patterned goods are
# replaced every season; comparing whole collections still finds their price.
COMPARE = {
    "product": PRODUCT_FIELDS + ["product__code", "product__name"],
    "level4": PRODUCT_FIELDS,
}
TABLE_BY = ["product_group", "level0", "level1", "level2", "level3", "level4", "product"]
EFFECTS = [e.name for e in definitions.CHANGE_EFFECTS]


def _totals(qs, fields):
    """{(fields…, unit family): (amount, quantity in the family's base unit)}"""
    rows = qs.values_list(*fields, "uom__family").annotate(amount=Sum("net_ex_tax"), quantity=Sum("qty_base")).order_by()
    return {row[:-2]: (float(row[-2] or 0), float(row[-1] or 0)) for row in rows}


def _split(now, before):
    """The parts of one item's change; `shift` is quantity and mix together, at last year's price."""
    if before is None:
        return {"new": now[0]}
    if now is None:
        return {"gone": -before[0]}
    (a1, q1), (a0, q0) = now, before
    if min(a1, q1, a0, q0) <= 0:
        return {"other": a1 - a0}
    at_old_price = a0 / q0 * q1
    return {"price": a1 - at_old_price, "shift": at_old_price - a0}


class _Tally:
    """Adds up items. Quantity and mix are told apart per unit family, never across units."""

    def __init__(self):
        self.now = self.before = self.at_old_price = self.comparable_now = self.comparable_before = 0.0
        self.parts = defaultdict(float)
        self.families = defaultdict(lambda: [0.0, 0.0, 0.0])  # amount before, quantity before, quantity now

    def add(self, family, now, before):
        self.now += now[0] if now else 0
        self.before += before[0] if before else 0
        parts = _split(now, before)
        for name, value in parts.items():
            self.parts[name] += value
        if "price" in parts:
            self.comparable_now += now[0]
            self.comparable_before += before[0]
            self.at_old_price += now[0] - parts["price"]
            total = self.families[family]
            total[0] += before[0]
            total[1] += before[1]
            total[2] += now[1]

    def result(self):
        quantity = sum(a0 / q0 * (q1 - q0) for a0, q0, q1 in self.families.values())
        effects = {**dict.fromkeys(EFFECTS, 0.0), **{k: v for k, v in self.parts.items() if k != "shift"},
                   "quantity": quantity, "mix": self.parts["shift"] - quantity}
        return {
            "value": self.now, "previous": self.before, "change": self.now - self.before,
            "change_pct": query.change_pct(self.now, self.before),
            "effects": effects,
            # Of the same goods: how much dearer, and how much more of them (weighted by last year's price).
            "price_change_pct": query.change_pct(self.comparable_now, self.at_old_price),
            "quantity_change_pct": query.change_pct(self.at_old_price, self.comparable_before),
            "comparable_pct": self.comparable_now / self.now * 100 if self.now > 0 else None,
        }


def explain(user, params, by="product_group", compare="product"):
    if by not in TABLE_BY:
        raise KeyError(f"گروه‌بندی ناشناخته: {by}")
    if compare not in COMPARE:
        raise KeyError(f"مبنای مقایسه ناشناخته: {compare}")
    if by == "product":
        compare = "product"
    period = query.resolve_period(params)
    previous = period.previous_year()
    fields = COMPARE[compare]
    now = _totals(query.lines(user, params, period), fields)
    before = _totals(query.lines(user, params, previous), fields)
    group = query.GROUP_FIELDS[by]
    positions = [fields.index(f) for f in group]
    total, rows = _Tally(), defaultdict(_Tally)
    for item in now.keys() | before.keys():
        pair = item[-1], now.get(item), before.get(item)
        total.add(*pair)
        rows[tuple(item[i] for i in positions)].add(*pair)
    table = []
    for values, tally in rows.items():
        key = dict(zip(group, values))
        table.append({"label": query.row_label(key), "filter": query.row_filter([by], key), **tally.result()})
    table.sort(key=lambda r: (-abs(r["change"]), r["label"]))
    return {
        "period": period.as_dict(), "previous_period": previous.as_dict(), "by": by, "compare": compare,
        "definitions": [e.as_dict() for e in definitions.CHANGE_EFFECTS],
        "total": total.result(), "count": len(table), "rows": table,
    }


def movers(user, params, by, limit=8):
    result = query.breakdown(user, params, [METRIC], [by])
    rows = []
    for row in result["rows"]:
        value, previous = row["values"][METRIC] or 0, row["previous"][METRIC] or 0
        rows.append({"label": row["label"], "filter": row["filter"], "value": value, "previous": previous,
                     "change": value - previous, "change_pct": row["change_pct"][METRIC]})
    up = sorted((r for r in rows if r["change"] > 0), key=lambda r: -r["change"])
    down = sorted((r for r in rows if r["change"] < 0), key=lambda r: r["change"])

    def side(items):
        return {"count": len(items), "total": sum(r["change"] for r in items), "rows": items[:limit]}

    return {"period": result["period"], "previous_period": result["previous_period"], "by": by,
            "up": side(up), "down": side(down)}
