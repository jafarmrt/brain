"""Target attainment with pace: are we where we should be by today?

For an annual target the expected share by today comes from, in order:
  1. the monthly targets of the same scope, if all twelve are set (or the
     monthly targets this annual target was added up from);
  2. the seasonal pattern of the same scope over the last N years;
  3. the share of days elapsed (linear).
Inside a month the share is the share of days elapsed.

A scope without a target of its own gets the sum of the finer targets inside
it (`targets.rollup`); such results carry `derived`.
"""

from django.db.models import Count, Min, Q, Sum

from core import jalali
from core.access import reach_of, sees_company_target
from core.models import SiteSettings
from metrics.query import change_pct, scoped_lines
from warehouse.models import SalesLine, SalesOrg

from .models import Target
from .rollup import Rollup, scope_of

MEASURE_FIELD = {"net_ex_tax": "net_ex_tax", "net": "net", "gross": "gross"}


def counts_only_units(settings):
    """Whether sales outside every target unit are left out of attainment.

    The units carry the targets, so sales that belong to none of them (raw
    materials, for example) would make the company look closer to its target
    than its units are. Without any unit defined there is nothing to go by,
    and all sales count.
    """
    if not settings.targets_only_in_units:
        return False
    if not hasattr(settings, "_has_units"):  # one settings object serves a whole request
        settings._has_units = SalesOrg.objects.filter(target_unit__isnull=False).exists()
    return settings._has_units


def counted_lines(user, settings, *, outside_units=False):
    """The sales that count towards targets; outside_units: those left out for having no target unit."""
    qs = scoped_lines(user)
    if not settings.targets_include_services:
        qs = qs.filter(product__kind="product")
    if counts_only_units(settings):
        qs = qs.filter(sales_org__target_unit__isnull=outside_units)
    elif outside_units:
        qs = qs.none()
    return qs


def scope_lines(target, user, settings):
    qs = counted_lines(user, settings)
    if target.target_unit_id:
        qs = qs.filter(sales_org__target_unit_id=target.target_unit_id)
    if target.product_group_id:
        qs = qs.filter(product__target_group_id=target.product_group_id)
    if target.org:
        qs = qs.filter(sales_org__org=target.org)
    if target.agent_id:
        qs = qs.filter(agent_id=target.agent_id)
    return qs


def quantity_family(target, settings):
    return target.product_group.unit_family if target.product_group_id else settings.default_quantity_family


def _sum(qs, field, family=None):
    flt = Q(uom__family=family) if family else Q()
    value = qs.aggregate(v=Sum(field, filter=flt))["v"]
    return float(value) if value is not None else 0.0


def complete_years(year, history_years):
    """Past years for which the warehouse holds sales in all twelve months."""
    rows = (
        SalesLine.objects.filter(jyear__gte=year - history_years, jyear__lt=year)
        .order_by().values("jyear").annotate(months=Count("jmonth", distinct=True))
    )
    return {row["jyear"] for row in rows if row["months"] == 12}


def seasonal_profile(qs, years, measure):
    """Average share of each month (1..12) over the given complete years, or None.

    A small agent or product group may well have a month without any sales;
    that is part of its pattern. Only the year in which the scope started is
    left out, because its first months are missing rather than empty.
    """
    if not years:
        return None
    by_year = {}
    for row in qs.filter(jyear__in=years).order_by().values("jyear", "jmonth").annotate(v=Sum(measure)):
        by_year.setdefault(row["jyear"], {})[row["jmonth"]] = float(row["v"] or 0)
    return profile_of(by_year, qs.aggregate(y=Min("jyear"))["y"])


def profile_of(by_year, first_year):
    """`seasonal_profile` from sales already added up: {year: {month: amount}}."""
    shares = []
    for year, sales in by_year.items():
        months = {month: max(amount, 0.0) for month, amount in sales.items()}
        total = sum(months.values())
        if total > 0 and (year > first_year or len(months) == 12):
            shares.append([months.get(m, 0) / total for m in range(1, 13)])
    if not shares:
        return None
    return [sum(s[m] for s in shares) / len(shares) for m in range(12)]


def linear_profile(year):
    total = jalali.year_length(year)
    return [jalali.month_length(year, m) / total for m in range(1, 13)]


def _same_scope(target):
    return Target.objects.filter(
        year=target.year, target_unit_id=target.target_unit_id,
        product_group_id=target.product_group_id, org=target.org, agent_id=target.agent_id,
    )


def _progress(year, as_of):
    """(month in progress, fraction of that month elapsed); handles past/future years."""
    if as_of.year > year:
        return 12, 1.0
    if as_of.year < year:
        return 1, 0.0
    return as_of.month, as_of.day / jalali.month_length(year, as_of.month)


def _status(pace_pct, warning_pct):
    if pace_pct is None:
        return "no_data"
    if pace_pct >= 100:
        return "ahead"
    if pace_pct >= warning_pct:
        return "close"
    return "behind"


def _block(target_value, actual, share, months_left, warning_pct):
    if target_value is None:
        return None
    target_value = float(target_value)
    expected = target_value * share
    pace = actual / expected * 100 if expected > 0 else None
    return {
        "target": target_value,
        "actual": actual,
        "attainment_pct": actual / target_value * 100 if target_value else None,
        "expected_to_date": expected,
        "pace_pct": pace,
        "forecast": actual / share if share > 0 else None,
        "forecast_pct": actual / share / target_value * 100 if share > 0 and target_value else None,
        "required_per_month": max(target_value - actual, 0) / months_left if months_left > 0 else None,
        "status": _status(pace, warning_pct),
    }


def evaluate(target, as_of, user=None, settings=None, *, monthly_amounts=None, history=None):
    """Compare one target with the sales in its scope.

    monthly_amounts: {month: amount} the annual target was added up from.
    history: `complete_years(...)`, when the caller has it already.
    """
    settings = settings or SiteSettings.load()
    measure = MEASURE_FIELD[settings.target_measure]
    qs = scope_lines(target, user, settings)
    family = quantity_family(target, settings)
    month_now, fraction = _progress(target.year, as_of)

    if target.month:
        start = jalali.clamp(target.year, target.month, 1)
        if (target.year, target.month) < (as_of.year, as_of.month):
            share = 1.0
        elif (target.year, target.month) > (as_of.year, as_of.month):
            share = 0.0
        else:
            share = fraction
        end = jalali.clamp(target.year, target.month, jalali.month_length(target.year, target.month))
        months_left = 1 - share
        basis = "days"
    else:
        start = jalali.clamp(target.year, 1, 1)
        end = jalali.clamp(target.year, 12, jalali.month_length(target.year, 12))
        monthly = {t.month: t for t in _same_scope(target).filter(month__isnull=False)}
        if len(monthly) == 12 and all(t.amount for t in monthly.values()):
            monthly_amounts = {m: t.amount for m, t in monthly.items()}
        total = sum(float(v) for v in (monthly_amounts or {}).values())
        if total > 0:
            profile = [float(monthly_amounts[m]) / total for m in range(1, 13)]
            basis = "monthly_targets"
        else:
            if history is None:
                history = complete_years(target.year, settings.seasonality_history_years)
            profile = seasonal_profile(qs, history, measure)
            basis = "seasonal" if profile else "days"
            profile = profile or linear_profile(target.year)
        share = sum(profile[: month_now - 1]) + profile[month_now - 1] * fraction
        months_left = 12 - (month_now - 1) - fraction
    if as_of < end:
        end = max(as_of, start)
    period_qs = qs.filter(date__range=(start.togregorian(), end.togregorian()))

    actual_amount = _sum(period_qs, measure)
    actual_qty = _sum(period_qs, "qty_base", family)
    previous_start, previous_end = jalali.previous_year_range(start, end)
    previous_qs = qs.filter(date__range=(previous_start.togregorian(), previous_end.togregorian()))
    previous_amount = _sum(previous_qs, measure)
    last_month = target.month or 12
    period_end = jalali.clamp(target.year, last_month, jalali.month_length(target.year, last_month))
    days_left = max((period_end.togregorian() - as_of.togregorian()).days, 0)

    return {
        "id": target.id,
        "label": target.scope_label(),
        "year": target.year,
        "month": target.month,
        "dimensions": {
            "target_unit": target.target_unit.name if target.target_unit_id else None,
            "product_group": target.product_group.name if target.product_group_id else None,
            "org": target.org or None,
            "agent": target.agent.name if target.agent_id else None,
        },
        "filter": {
            key: value for key, value in (
                ("target_unit", target.target_unit_id), ("product_group", target.product_group_id),
                ("org", target.org or None), ("agent", target.agent.name if target.agent_id else None),
            ) if value
        },
        "as_of": as_of.strftime("%Y/%m/%d"),
        "days_left": days_left,
        "expected_share_pct": share * 100,
        "pace_basis": basis,
        "amount": _block(target.amount, actual_amount, share, months_left, settings.pace_warning_pct),
        "amount_vs_last_year_pct": change_pct(actual_amount, previous_amount),
        "quantity": _block(target.quantity, actual_qty, share, months_left, settings.pace_warning_pct),
        "quantity_unit": family,
        # Only for the company: what its attainment leaves out, so the page can say so.
        "outside_units": None if target.dimension_key() else _sum(
            counted_lines(user, settings, outside_units=True)
            .filter(date__range=(start.togregorian(), end.togregorian())), measure),
    }


def visible_scopes(scopes, reach):
    """The scopes that lie entirely inside what a user may see (`core.access.Reach`).

    A target that also covers other sales (the company, a product group) is
    hidden: its number belongs to others too, and comparing it with this user's
    sales alone would be wrong. The company target can be opened to a user, and
    is then compared with the sales of the whole company (`sees_company_target`).
    """
    def confined(field, model, values):
        """Which of `values` have sales structure or sales only in visible sections."""
        seen = {}
        path = "id" if model is SalesOrg else "sales_org_id"
        rows = model.objects.filter(**{f"{field}__in": values}).order_by().values_list(field, path).distinct()
        for value, section in rows:
            seen.setdefault(value, set()).add(section)
        return {value for value, found in seen.items() if found <= reach.sections}

    orgs = reach.orgs | confined("org", SalesOrg, {s["org"] for s in scopes if "org" in s})
    units = reach.units | confined("target_unit", SalesOrg, {s["target_unit"] for s in scopes if "target_unit" in s})
    agents = confined("agent", SalesLine, {s["agent"] for s in scopes if "agent" in s})
    return [
        s for s in scopes
        if s.get("org") in orgs or s.get("target_unit") in units or s.get("agent") in agents
    ]


def attainment(year, *, month=None, dims=None, as_of=None, user=None):
    """Evaluate the targets of a period.

    dims: None → every target entered for the period; () → the company;
    ('target_unit',) → every target unit; and so on. With dims given, a scope
    that has no target of its own gets the sum of the finer ones.
    """
    settings = SiteSettings.load()
    targets = list(Target.objects.filter(year=year).select_related("target_unit", "product_group", "agent"))
    own = {frozenset(scope_of(t).items()): t for t in targets if t.month == month}
    if dims is None:
        scopes = [dict(key) for key in own]
        related = {key: target for key, target in own.items()}
    else:
        dims = [d for d in Target.DIMENSIONS if d in dims]
        rollup = Rollup(targets)
        related = {frozenset(zip(dims, key)): t for key, t in rollup.scopes(dims, month).items()}
        scopes = [dict(key) for key in related]
    reach = reach_of(user)
    if reach is not None:
        company = [s for s in scopes if not s and sees_company_target(user)]
        scopes = company + visible_scopes(scopes, reach)
    history = complete_years(year, settings.seasonality_history_years)

    results = []
    for scope in scopes:
        key = frozenset(scope.items())
        target, monthly_amounts, counts = own.get(key), None, {}
        if dims is not None:
            entered = target
            target = Target(year=year, month=month, **{d: getattr(related[key], d) for d in scope})
            family = quantity_family(target, settings)
            for name, usable in (
                ("amount", lambda t: True),
                ("quantity", lambda t: quantity_family(t, settings) == family),
            ):
                value = getattr(entered, name) if entered else None
                if value is None:
                    found = rollup.value(scope, name, month, usable)
                    if found is None:
                        continue
                    value, counts[name], by_month = found
                    monthly_amounts = monthly_amounts or by_month
                if month is None and not monthly_amounts:
                    monthly_amounts = rollup.month_plan(scope, name, value, usable)
                setattr(target, name, value)
            if target.amount is None and target.quantity is None:
                continue
            target.id = entered.id if entered else None
        # The company target, for whoever may see it, is compared with the whole company's sales.
        result = evaluate(target, as_of, user=user if scope else None, settings=settings,
                          monthly_amounts=monthly_amounts, history=history)
        result["derived"] = bool(counts)
        result["derived_count"] = max(counts.values(), default=0)
        results.append(result)
    order = {"behind": 0, "close": 1, "ahead": 2, "no_data": 3}
    results.sort(key=lambda r: (order[(r["amount"] or r["quantity"] or {"status": "no_data"})["status"]],
                                (r["amount"] or r["quantity"] or {}).get("pace_pct") or 0))
    return results
