"""Target attainment with pace: are we where we should be by today?

For an annual target the expected share by today comes from, in order:
  1. the monthly targets of the same scope, if all twelve are set;
  2. the seasonal pattern of the same scope over the last N years;
  3. the share of days elapsed (linear).
Inside a month the share is the share of days elapsed.
"""

from django.db.models import Q, Sum

from core import jalali
from core.models import SiteSettings
from metrics.query import change_pct, scoped_lines

from .models import Target

MEASURE_FIELD = {"net_ex_tax": "net_ex_tax", "net": "net", "gross": "gross"}


def scope_lines(target, user, settings):
    qs = scoped_lines(user)
    if not settings.targets_include_services:
        qs = qs.filter(product__kind="product")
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
    flt = Q(product__uom__family=family) if family else Q()
    value = qs.aggregate(v=Sum(field, filter=flt))["v"]
    return float(value) if value is not None else 0.0


def seasonal_profile(qs, year, measure, history_years):
    """Average share of each month (1..12) over complete past years, or None."""
    rows = (
        qs.filter(jyear__gte=year - history_years, jyear__lt=year)
        .values("jyear", "jmonth").annotate(v=Sum(measure))
    )
    by_year = {}
    for row in rows:
        by_year.setdefault(row["jyear"], {})[row["jmonth"]] = float(row["v"] or 0)
    shares = []
    for months in by_year.values():
        total = sum(months.values())
        if total > 0 and len(months) == 12:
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


def evaluate(target, as_of, user=None, settings=None):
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
            total = sum(float(t.amount) for t in monthly.values())
            profile = [float(monthly[m].amount) / total for m in range(1, 13)]
            basis = "monthly_targets"
        else:
            profile = seasonal_profile(qs, target.year, measure, settings.seasonality_history_years)
            basis = "seasonal" if profile else "days"
            profile = profile or linear_profile(target.year)
        share = sum(profile[: month_now - 1]) + profile[month_now - 1] * fraction
        months_left = 12 - (month_now - 1) - fraction
    if as_of < end:
        end = max(as_of, start)
    period_qs = qs.filter(date__range=(start.togregorian(), end.togregorian()))

    actual_amount = _sum(period_qs, measure)
    actual_qty = _sum(period_qs, "qty_base", family)
    previous_qs = qs.filter(date__range=(
        jalali.clamp(start.year - 1, start.month, start.day).togregorian(),
        jalali.clamp(end.year - 1, end.month, end.day).togregorian(),
    ))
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
    }


def attainment(year, *, month=None, dims=None, as_of=None, user=None):
    """Evaluate the targets of a period.

    dims: None → every target; () → company target only; ('target_unit',) →
    targets set on the target unit only; and so on.
    """
    settings = SiteSettings.load()
    qs = Target.objects.filter(year=year, month=month).select_related("target_unit", "product_group", "agent")
    results = []
    for target in qs:
        if dims is not None and set(target.dimension_key()) != set(dims):
            continue
        results.append(evaluate(target, as_of, user=user, settings=settings))
    order = {"behind": 0, "close": 1, "ahead": 2, "no_data": 3}
    results.sort(key=lambda r: (order[(r["amount"] or r["quantity"] or {"status": "no_data"})["status"]],
                                (r["amount"] or r["quantity"] or {}).get("pace_pct") or 0))
    return results
