"""Customer behaviour: who is overdue against their own rhythm, who is new, who was lost.

Every customer is compared with themselves, not with one limit for all: someone
who buys every month is late after two, a yearly project customer is not.
"""

import datetime
from collections import Counter, defaultdict

from django.db.models import Count, Max, Min, Sum

from core import jalali
from core.models import SiteSettings
from warehouse.models import Customer

from . import definitions, query

STATUSES = {s.name: s for s in definitions.CUSTOMER_STATUSES}
LISTED = ["overdue", "lost", "new", "active"]
YEAR = datetime.timedelta(days=365)


def date_text(day):
    return jalali.parse(day).strftime("%Y/%m/%d") if day else None


def latest_agents(sales):
    """{customer id: agent of the latest sale}; the agent that sold to them long ago is not the one to call."""
    agents = {}
    for customer, agent, _day in sales.values_list("customer", "agent__name").annotate(day=Max("date")).order_by("day", "agent__name"):
        agents[customer] = agent
    return agents


def _facts(qs, start, end, settings):
    """{customer id: facts and status} from the lines in `qs`, as seen on `end`."""
    qs = qs.filter(date__lte=end)
    sales = qs.filter(is_return=False)
    out = {
        row["customer"]: row
        for row in sales.values("customer").annotate(first=Min("date"), last=Max("date")).order_by()
    }
    window = end - YEAR * settings.customer_rhythm_years
    rhythm = {
        row["customer"]: row
        for row in sales.filter(date__gte=window).values("customer")
        .annotate(start=Min("date"), days=Count("date", distinct=True)).order_by()
    }
    agents = latest_agents(sales)
    amounts = defaultdict(float)
    # A customer lost during the period bought last up to `lost_days` before it.
    oldest = start - datetime.timedelta(days=settings.customer_lost_days) - YEAR
    for customer, day, amount in (
        qs.filter(date__gte=oldest).values_list("customer", "date").annotate(amount=Sum("net_ex_tax")).order_by()
    ):
        if customer in out and day > out[customer]["last"] - YEAR:
            amounts[customer] += float(amount or 0)

    lost_after = datetime.timedelta(days=settings.customer_lost_days)
    for customer, row in out.items():
        since = (end - row["last"]).days
        days = rhythm.get(customer, {}).get("days", 0)
        interval = None
        if days >= settings.customer_overdue_min_purchases:
            interval = (row["last"] - rhythm[customer]["start"]).days / (days - 1)
        limit = None
        if interval is not None:
            limit = max(settings.customer_overdue_min_days, interval * settings.customer_overdue_factor)
        if since > settings.customer_lost_days:
            status = "lost" if row["last"] + lost_after >= start else "inactive"
        elif limit is not None and since > limit:
            status = "overdue"
        elif row["first"] >= start:
            status = "new"
        else:
            status = "active"
        row.update(status=status, days_since=since, interval_days=interval, agent=agents.get(customer),
                   purchase_days=days, year_amount=amounts[customer])
    return out


def as_of(params):
    """The day the customers are judged on: the end of the period, but never after the data."""
    latest = query.latest_data_date()
    period = query.resolve_period(params, latest)
    start, end = period.gregorian()
    return start, min(end, latest.togregorian())


def rules(settings):
    return {
        "overdue_factor": settings.customer_overdue_factor,
        "overdue_min_days": settings.customer_overdue_min_days,
        "overdue_min_purchases": settings.customer_overdue_min_purchases,
        "lost_days": settings.customer_lost_days,
    }


def overview(user, params, status="overdue"):
    """Customers of one status, the largest first, with counts of every status and per agent.

    The agent filter picks customers by their latest agent. Filtering the lines
    instead would call a customer late who only moved to a colleague.
    """
    if status not in LISTED:
        raise KeyError(f"وضعیت ناشناخته: {status}")
    settings = SiteSettings.load()
    start, end = as_of(params)
    agents = set(query.values_of(params.get("agent")))
    qs = query.apply_filters(query.scoped_lines(user), {**params, "agent": None})
    facts = {c: f for c, f in _facts(qs, start, end, settings).items() if not agents or f["agent"] in agents}

    counts = Counter(f["status"] for f in facts.values())
    amounts = defaultdict(float)
    per_agent = defaultdict(lambda: {"overdue": 0, "lost": 0, "customers": 0, "amount": 0.0})
    for fact in facts.values():
        amounts[fact["status"]] += fact["year_amount"]
        if fact["status"] in LISTED:
            row = per_agent[fact["agent"]]
            row["customers"] += 1
            if fact["status"] in ("overdue", "lost"):
                row[fact["status"]] += 1
            if fact["status"] == "overdue":
                row["amount"] += fact["year_amount"]
    chosen = {c: f for c, f in facts.items() if f["status"] == status}
    people = Customer.objects.in_bulk(chosen)
    rows = [{
        "code": people[c].code, "name": people[c].name, "city": people[c].city, "agent": f["agent"],
        "last": date_text(f["last"]), "days_since": f["days_since"], "interval_days": f["interval_days"],
        "year_amount": f["year_amount"],
    } for c, f in chosen.items()]
    rows.sort(key=lambda r: (-r["year_amount"], r["name"]))
    return {
        "as_of": date_text(end), "from": date_text(start), "status": status, "rules": rules(settings),
        "statuses": [{**STATUSES[s].as_dict(), "count": counts[s], "amount": amounts[s]} for s in LISTED],
        "agents": sorted(
            ({"agent": a, "label": a or query.UNKNOWN_LABEL, **row} for a, row in per_agent.items()),
            key=lambda r: (-r["amount"], -r["overdue"], r["label"]),
        ),
        "count": len(rows), "rows": rows,
    }


PROFILE_METRICS = ["net_ex_tax", "invoice_count", "avg_invoice", "qty_area", "discount_pct", "return_ratio"]


def profile(user, params, code):
    """One customer's file; None when this user may not see any of their invoices."""
    settings = SiteSettings.load()
    qs = query.apply_filters(query.scoped_lines(user), {"kind": params.get("kind", "product"), "customer": None})
    qs = qs.filter(customer__code=code)
    customer = Customer.objects.filter(code=code).first()
    start, end = as_of({})
    facts = _facts(qs, start, end, settings).get(customer.pk) if customer else None
    if facts is None:
        return None
    years = query.compute(PROFILE_METRICS, qs, group_by=["year"])
    return {
        "code": customer.code, "name": customer.name, "city": customer.city, "since_year": customer.since_year,
        "agent": facts["agent"], "status": STATUSES[facts["status"]].as_dict(), "as_of": date_text(end),
        "first": date_text(facts["first"]), "last": date_text(facts["last"]), "days_since": facts["days_since"],
        "interval_days": facts["interval_days"], "year_amount": facts["year_amount"], "rules": rules(settings),
        "metrics": PROFILE_METRICS, "total": query.compute(PROFILE_METRICS, qs),
        "years": [{"year": r["key"]["jyear"], "values": r["values"]} for r in reversed(years)],
    }
