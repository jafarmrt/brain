"""Targets in tables: month by month, and in combinations such as agent × product group.

`attainment.evaluate` answers for one target. Here the same rules are applied to
every cell of a table with a handful of queries, so a cell always agrees with
the target page for the same scope (`tests.BoardTests` checks that).
"""

from collections import defaultdict

from django.db.models import Min, Sum

from core import jalali
from core.access import reach_of, sees_company_target, sees_everything
from core.models import SiteSettings
from metrics.query import change_pct
from warehouse.models import Agent

from . import attainment as rules
from .models import ProductGroup, Target, TargetUnit
from .rollup import Rollup

FIELDS = {
    "target_unit": "sales_org__target_unit_id",
    "product_group": "product__target_group_id",
    "org": "sales_org__org",
    "agent": "agent_id",
}
MEASURES = ("amount", "quantity")
MONTHS = range(1, 13)
COMPARED_YEARS = 4


def names():
    """{dimension: {value: (order, name)}} for labels and sorting."""
    return {
        "target_unit": {u.id: (u.order, u.name) for u in TargetUnit.objects.all()},
        "product_group": {g.id: (g.order, g.name) for g in ProductGroup.objects.all()},
        "agent": {a.id: (0, a.name) for a in Agent.objects.all()},
    }


class Board:
    """The targets and sales of one year inside `base`, seen on `as_of`."""

    def __init__(self, year, *, measure="amount", as_of=None, user=None, base=None, settings=None):
        self.year, self.as_of, self.user = year, as_of, user
        self.measure = measure
        self.base = base or {}
        self.settings = settings or SiteSettings.load()
        self.amount_field = rules.MEASURE_FIELD[self.settings.target_measure]
        self.month_now, self.fraction = rules._progress(year, as_of)
        self.history = rules.complete_years(year, self.settings.seasonality_history_years)
        self.reach = reach_of(user)
        self.rollup = Rollup(Target.objects.filter(year=year).select_related("product_group"))
        # Parts of a year are judged against all targets, so `months` is set before narrowing.
        self.rollup.items = [i for i in self.rollup.items if all(i[1].get(d) == v for d, v in self.base.items())]

        lines = rules.counted_lines(user, self.settings).filter(date__lte=as_of.togregorian())
        self.lines = lines.filter(**{FIELDS[d]: v for d, v in self.base.items()})
        self._cells = {}

    # --- Reading ------------------------------------------------------------

    def _grouped(self, qs, dims, *extra):
        """[(key, *extra, unit family or "", amount, quantity)] added up by the database."""
        rows = (
            qs.values_list(*(FIELDS[d] for d in dims), *extra, "uom__family")
            .annotate(a=Sum(self.amount_field), q=Sum("qty_base")).order_by()
        )
        n = len(dims)
        return [(row[:n], *row[n:-3], row[-3] or "", float(row[-2] or 0), float(row[-1] or 0)) for row in rows]

    def _between(self, dims, start, end):
        """{key: {family or None: value}}; None holds the amount of every family."""
        out = defaultdict(lambda: defaultdict(float))
        days = start.togregorian(), end.togregorian()
        for key, family, amount, quantity in self._grouped(self.lines.filter(date__range=days), dims):
            out[key][None] += amount
            out[key][family] += quantity
        return out

    def _family(self, scope, part):
        group = scope.get("product_group")
        if not group:
            return self.settings.default_quantity_family
        return next(t.product_group.unit_family for t, _ in part.items if t.product_group_id == group)

    # --- One scope ----------------------------------------------------------

    def _targets(self, scope, part, family):
        """The year's target, the entered month targets, and the amounts that shape the year."""
        usable = {
            "amount": lambda t: True,
            "quantity": lambda t: rules.quantity_family(t, self.settings) == family,
        }
        found = {m: part.value(scope, m, None, usable[m]) for m in MEASURES}
        year_target = {m: f[0] if f else None for m, f in found.items()}
        entered = {
            m: (f[2] or part.month_plan(scope, m, f[0], usable[m])) if f else None for m, f in found.items()
        }
        shape = entered["amount"] or entered["quantity"]
        own = {t.month: t for t, s in part.items if t.month and s.keys() == scope.keys()}
        if len(own) == 12 and all(t.amount for t in own.values()):
            shape = {m: t.amount for m, t in own.items()}
            for field in MEASURES:
                values = {m: getattr(t, field) for m, t in own.items()}
                if None not in values.values():
                    entered[field] = values
        value, months = year_target[self.measure], entered[self.measure]
        partial = {}
        if value is None:
            for m in MONTHS:
                month = part.value(scope, self.measure, m, usable[self.measure])
                partial[m] = float(month[0]) if month else None
        return value, months, partial, shape

    def _profile(self, shape, history, first_year):
        total = sum(float(v) for v in (shape or {}).values())
        if total > 0:
            return [float(shape[m]) / total for m in MONTHS], "monthly_targets"
        seasonal = rules.profile_of(history, first_year) if history else None
        return (seasonal, "seasonal") if seasonal else (rules.linear_profile(self.year), "days")

    def month_share(self, month):
        """How much of a month has passed: 1, 0, or the part of the running month."""
        if month < self.month_now:
            return 1.0
        return self.fraction if month == self.month_now else 0.0

    def block(self, target, actual, share, months_left=0):
        return rules._block(target, actual, share, months_left, self.settings.pace_warning_pct)

    # --- Many scopes --------------------------------------------------------

    def cells(self, dims=()):
        """{key: cell} for every combination of `dims` that has targets and may be seen."""
        dims = tuple(dims)
        if dims not in self._cells:
            self._cells[dims] = self._evaluate(dims)
        return self._cells[dims]

    def _evaluate(self, dims):
        parts = self.rollup.split(dims)
        scopes = {key: {**self.base, **dict(zip(dims, key))} for key in parts}
        if self.reach is not None:
            seen = {frozenset(s.items()) for s in rules.visible_scopes(list(scopes.values()), self.reach)}
            scopes = {key: s for key, s in scopes.items() if frozenset(s.items()) in seen}
        if not scopes:
            return {}

        years = {self.year, *self.history}
        sales = defaultdict(lambda: defaultdict(lambda: defaultdict(float)))  # key → (year, month) → family → value
        for key, year, month, family, amount, quantity in self._grouped(self.lines.filter(jyear__in=years), dims, "jyear", "jmonth"):
            sales[key][year, month][None] += amount
            sales[key][year, month][family] += quantity
        first = {(): self.lines.aggregate(y=Min("jyear"))["y"]}
        if dims:
            by_scope = self.lines.values_list(*(FIELDS[d] for d in dims)).annotate(y=Min("jyear")).order_by()
            first = {row[:-1]: row[-1] for row in by_scope}
        start = jalali.clamp(self.year, 1, 1)
        end = min(self.as_of, jalali.clamp(self.year, 12, jalali.month_length(self.year, 12)))
        previous = self._between(dims, *jalali.previous_year_range(start, end)) if end >= start else {}

        out = {}
        for key, scope in scopes.items():
            family = self._family(scope, parts[key])
            unit = None if self.measure == "amount" else family
            value, entered, partial, shape = self._targets(scope, parts[key], family)
            if value is None and not any(v is not None for v in partial.values()):
                continue
            mine = sales.get(key, {})
            history = defaultdict(dict)
            for (year, month), found in mine.items():
                if year in self.history:
                    history[year][month] = found[None]
            profile, basis = self._profile(shape, history, first.get(key))
            if value is None:
                months = partial
            elif entered:
                months = {m: float(entered[m]) for m in MONTHS}
            else:
                months = {m: float(value) * profile[m - 1] for m in MONTHS}
            actual = {m: mine[self.year, m][unit] if (self.year, m) in mine else 0.0 for m in MONTHS}
            total = sum(actual.values())
            share = sum(profile[: self.month_now - 1]) + profile[self.month_now - 1] * self.fraction
            before = previous.get(key, {}).get(unit, 0.0) if previous else 0.0
            out[key] = {
                "scope": scope, "unit": family, "basis": basis, "entered_months": bool(entered) or value is None,
                "month_targets": months, "month_actuals": actual, "actual": total, "previous": before,
                "year": self.block(value, total, share, 12 - (self.month_now - 1) - self.fraction),
            }
        return out

    def month_cell(self, cell, month, cumulative=False):
        """A month of a cell, or the year from its start to the end of that month."""
        months = range(1, month + 1) if cumulative else (month,)
        targets = [cell["month_targets"][m] for m in months]
        if None in targets:
            return None
        target = sum(targets)
        passed = sum(t * self.month_share(m) for t, m in zip(targets, months))
        started = self.month_share(month) > 0
        share = passed / target if target else 0.0
        return {**self.block(target, sum(cell["month_actuals"][m] for m in months), share), "started": started}


# --- What the pages ask for --------------------------------------------------

def _cell(block):
    """What a table shows of a block."""
    if block is None:
        return None
    return {k: block[k] for k in ("target", "actual", "attainment_pct", "expected_to_date", "pace_pct", "status")} | {
        "started": block.get("started", True),
    }


def _public_filter(scope, known):
    return {d: known[d][v][1] if d == "agent" else v for d, v in scope.items()}


def _label(dim, value, known):
    return known[dim][value][1] if dim in known else str(value)


def options(board, known, user):
    """The units, groups, agents and branches that have targets this year and this user may see, for the filters."""
    free = board
    if board.base or board.user != user:
        free = Board(board.year, as_of=board.as_of, user=user, settings=board.settings)
    out = {}
    for dim in Target.DIMENSIONS:
        scopes = [{dim: key[0]} for key in free.rollup.split((dim,))]
        if free.reach is not None:
            scopes = rules.visible_scopes(scopes, free.reach)
        values = [s[dim] for s in scopes]
        values.sort(key=lambda v: known[dim][v] if dim in known else (0, str(v)))
        out[dim] = [{"value": _label(dim, v, known) if dim == "agent" else v, "label": _label(dim, v, known)} for v in values]
    return out


def progress(year, *, user=None, **kwargs):
    """Target and sales of one scope: month by month, added up, and beside the years before."""
    # The company target, for whoever may see it, is compared with the whole company's sales.
    opened = not kwargs.get("base") and sees_company_target(user) and not sees_everything(user)
    kwargs["user"] = None if opened else user
    board = Board(year, **kwargs)
    known = names()
    cell = board.cells().get(())
    months = []
    if cell:
        start = jalali.clamp(year - 1, 1, 1)
        end = jalali.clamp(year - 1, 12, jalali.month_length(year - 1, 12))
        unit = None if board.measure == "amount" else cell["unit"]
        before = defaultdict(float)
        for _key, month, family, amount, quantity in board._grouped(
            board.lines.filter(date__range=(start.togregorian(), end.togregorian())), (), "jmonth"
        ):
            before[month] += amount if unit is None else quantity if family == unit else 0
        for m in MONTHS:
            months.append({
                "month": m, "previous": before[m], "progress": board.month_share(m),
                "own": _cell(board.month_cell(cell, m)), "running": _cell(board.month_cell(cell, m, cumulative=True)),
            })
    years = []
    for y in range(year - COMPARED_YEARS + 1, year + 1):
        other = board if y == year else Board(y, **{**kwargs, "settings": board.settings})
        found = other.cells().get(())
        if found and found["year"]:
            years.append({"year": y, "complete": other.month_share(12) == 1, **_cell(found["year"])})
    entered = sum(cell["month_targets"].values()) if cell and cell["entered_months"] and cell["year"] else None
    return {
        "year": year, "as_of": board.as_of.strftime("%Y/%m/%d"), "measure": board.measure, "units_only": rules.counts_only_units(board.settings),
        "unit": cell["unit"] if cell else None, "basis": cell["basis"] if cell else None,
        "entered_months": cell["entered_months"] if cell else None, "entered_total": entered,
        "total": _cell(cell["year"]) if cell else None, "months": months, "years": years,
        "options": options(board, known, user),
    }


def grid(year, rows, column, *, month=None, cumulative=False, **kwargs):
    """A table of targets.

    rows: one or two dimensions, the second inside the first; column: a dimension
    or "month". Without months in the columns, `month` narrows the table to one
    month, or with `cumulative` to the year up to its end.
    """
    dims = [*rows, *([] if column == "month" else [column])]
    if not 1 <= len(rows) <= 2 or len(set(dims)) != len(dims) or set(dims) - set(FIELDS):
        raise KeyError("سطر و ستون جدول باید تفکیک‌های متفاوتی از هدف باشند.")
    board = Board(year, **kwargs)
    known = names()

    if column == "month":
        columns = [(m,) for m in MONTHS]
        heads = [{"value": m, "label": jalali.MONTH_NAMES[m - 1], "unit": None} for m in MONTHS]
    else:
        found = board.cells((column,))
        inside = {key[-1:] for key in board.cells((*rows[:1], column))}  # visible only within a row, e.g. for a branch
        units = {key[-1:]: c["unit"] for source in (board.cells((*rows[:1], column)), found) for key, c in source.items()}
        columns = sorted(found.keys() | inside, key=lambda k: known[column][k[0]] if column in known else (0, str(k[0])))
        heads = [{"value": k[0], "label": _label(column, k[0], known), "unit": units[k]} for k in columns]

    month = month if column != "month" else None

    def shown(cell):
        return _cell(board.month_cell(cell, month, cumulative) if month else cell["year"])

    def sold(cell):
        months = MONTHS if not month else range(1, month + 1) if cumulative else (month,)
        return sum(cell["month_actuals"][m] for m in months)

    def across(prefix_dims, key, cell):
        if column == "month":
            return [_cell(board.month_cell(cell, m, cumulative)) if cell else None for m in MONTHS]
        inner = board.cells((*prefix_dims, column))
        return [shown(inner[(*key, *c)]) if (*key, *c) in inner else None for c in columns]

    def lines(level):
        row_dims = tuple(rows[: level + 1])
        out = []
        for key, cell in board.cells(row_dims).items():
            out.append((key, {
                "label": _label(row_dims[-1], key[-1], known), "level": level, "unit": cell["unit"],
                "filter": _public_filter(cell["scope"], known),
                "cells": across(row_dims, key, cell), "total": shown(cell),
            }))
        out.sort(key=lambda r: (-(r[1]["total"] or {"target": 0})["target"], r[1]["label"]))
        return out

    outer = lines(0)
    table = []
    children = lines(1) if len(rows) == 2 else []
    for key, row in outer:
        table.append(row)
        table += [child for child_key, child in children if child_key[0] == key[0]]
    # A branch user may see an agent of a unit without seeing the unit itself.
    parents = {key for key, _ in outer}
    table += [child for child_key, child in children if child_key[:1] not in parents]
    whole = board.cells().get(())
    covered = sum(sold(cell) for cell in board.cells(tuple(rows[:1])).values())
    return {
        "year": year, "as_of": board.as_of.strftime("%Y/%m/%d"), "measure": board.measure, "units_only": rules.counts_only_units(board.settings),
        "rows_by": list(rows), "column": column, "month": month, "cumulative": cumulative,
        "columns": heads, "rows": table,
        "total": {
            "unit": whole["unit"], "cells": across((), (), whole), "total": shown(whole),
        } if whole else None,
        # Sales of agents, groups … without a target: part of the total, but in no row.
        "without_target": sold(whole) - covered if whole and board.measure == "amount" else None,
        "options": options(board, known, board.user),
    }


def report(year, by, *, month=None, **kwargs):
    """From the start of the year to a month, and that month alone, against target and last year."""
    if by not in FIELDS:
        raise KeyError(f"بعد ناشناخته: {by}")
    as_of = kwargs.pop("as_of")
    month = month or (as_of.month if as_of.year == year else 12)
    as_of = min(as_of, jalali.clamp(year, month, jalali.month_length(year, month)))
    board = Board(year, as_of=as_of, **kwargs)
    known = names()
    start = jalali.clamp(year, month, 1)

    def lines(dims):
        cells = board.cells(dims)
        before = board._between(dims, *jalali.previous_year_range(start, as_of)) if as_of >= start else {}
        for key, cell in cells.items():
            unit = None if board.measure == "amount" else cell["unit"]
            own = board.month_cell(cell, month)
            last_year = before[key][unit] if key in before else 0.0
            yield key, {
                "unit": cell["unit"], "filter": _public_filter(cell["scope"], known),
                "year_target": cell["year"]["target"] if cell["year"] else None,
                "period": _cell(cell["year"]) or {"actual": cell["actual"]}, "period_previous": cell["previous"],
                "period_change_pct": change_pct(cell["actual"], cell["previous"]),
                "month": _cell(own) or {"actual": cell["month_actuals"][month]}, "month_previous": last_year,
                "month_change_pct": change_pct(cell["month_actuals"][month], last_year),
            }

    rows = [{"label": _label(by, key[0], known), **row} for key, row in lines((by,))]
    rows.sort(key=lambda r: (-(r["year_target"] or 0), r["label"]))
    return {
        "year": year, "month": month, "as_of": as_of.strftime("%Y/%m/%d"), "measure": board.measure, "by": by,
        "units_only": rules.counts_only_units(board.settings),
        "month_complete": board.month_share(month) == 1, "rows": rows,
        "total": next((row for _, row in lines(())), None), "options": options(board, known, board.user),
    }
