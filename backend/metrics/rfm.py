"""RFM: how recently, how often and how much each customer buys, scored 1 to 5 against the others.

Each score is a fifth of the customers: 5 for the best fifth. The three scores
together name a segment (definitions.RFM_SEGMENTS). Two methods, chosen in the
settings: the usual one, and the one behind the company's Power BI report.
"""

import datetime

import numpy as np
from django.db.models import Count, F, FloatField, Max, Q, Sum

from core.models import SiteSettings
from warehouse.models import Customer

from . import definitions, query
from .customers import YEAR, as_of, date_text, latest_agents

SEGMENTS = {s.name: s for s in definitions.RFM_SEGMENTS}
SEGMENT_OF = {score: s.name for s in definitions.RFM_SEGMENTS for score in s.scores}
DIMENSIONS = ("recency", "frequency", "monetary")
NOT_CUSTOMER_FILTERS = {"agent", "kind"}


def score(values):
    """({customer: 1..5}, the four limits between the fifths). None, an unknown value, scores 1.

    Equal values always get the same score, so the fifths are only roughly equal.
    """
    known = [v for v in values.values() if v is not None]
    if not known:
        return dict.fromkeys(values, 1), []
    limits = [float(x) for x in np.percentile(np.array(known, dtype=float), [20, 40, 60, 80])]
    return {c: 1 if v is None else 1 + sum(float(v) > limit for limit in limits) for c, v in values.items()}, limits


def _standard(lines):
    rows = lines.values("customer").annotate(
        last=Max("date", filter=definitions.SALE), frequency=Count(definitions.INVOICE, distinct=True, filter=definitions.SALE),
        amount=Sum("net_ex_tax"),
    ).filter(last__isnull=False).order_by()
    return {r["customer"]: {**r, "monetary": float(r["amount"] or 0)} for r in rows}


def _like_report(lines):
    """Found by comparing the report's scores with the invoices of customers whose every purchase is known.

    Every invoice line counts, returns and services too, and the monetary
    score is the average price of a unit, whatever the unit is.
    """
    rows = lines.values("customer").annotate(
        last=Max("date"), frequency=Count("id"), amount=Sum("net_ex_tax"),
        net=Sum("net"), units=Sum(F("qty"), output_field=FloatField()),
    ).order_by()
    return {
        r["customer"]: {**r, "monetary": float(r["net"]) / r["units"] if abs(r["units"] or 0) > 1e-9 else None}
        for r in rows
    }


def _limit_texts(limits):
    recency = [date_text(datetime.date.fromordinal(int(x))) for x in limits["recency"]]
    return {**limits, "recency": recency}


def overview(user, params, segment=None):
    """Every segment with its size, and the customers of one of them, the largest first.

    Scores compare a customer with everyone this user may see. The filters
    only pick customers from the result: a customer's segment must not change
    because the page is narrowed to one channel.
    """
    if segment and segment not in SEGMENTS:
        raise KeyError(f"بخش ناشناخته: {segment}")
    settings = SiteSettings.load()
    _start, end = as_of(params)
    method = settings.rfm_method
    lines = query.scoped_lines(user).filter(date__lte=end)
    start = None
    if method == "standard":
        start = end - YEAR * settings.rfm_years
        lines = query.apply_filters(lines, {"kind": params.get("kind", "product")}).filter(date__gt=start)
    facts = (_standard if method == "standard" else _like_report)(lines)
    values = {"recency": {c: f["last"].toordinal() for c, f in facts.items()},
              **{d: {c: f[d] for c, f in facts.items()} for d in ("frequency", "monetary")}}
    limits = {}
    for name in DIMENSIONS:
        scores, limits[name] = score(values[name])
        for customer, value in scores.items():
            facts[customer][f"{name}_score"] = value
    for fact in facts.values():
        fact["score"] = "".join(str(fact[f"{d}_score"]) for d in DIMENSIONS)
        fact["segment"] = SEGMENT_OF[fact["score"]]

    scored = len(facts)
    agents = latest_agents(lines.filter(is_return=False) if method == "standard" else lines)
    wanted_agents = set(query.values_of(params.get("agent")))
    if any(params.get(k) for k in query.FILTER_FIELDS if k not in NOT_CUSTOMER_FILTERS):
        inside = set(query.apply_filters(lines, {**params, "agent": None, "kind": "all"}).values_list("customer", flat=True))
        facts = {c: f for c, f in facts.items() if c in inside}
    if wanted_agents:
        facts = {c: f for c, f in facts.items() if agents.get(c) in wanted_agents}

    total = sum(float(f["amount"] or 0) for f in facts.values())
    segments = []
    for s in definitions.RFM_SEGMENTS:
        members = [f for f in facts.values() if f["segment"] == s.name]
        amount = sum(float(f["amount"] or 0) for f in members)
        segments.append({
            **s.as_dict(), "count": len(members), "amount": amount,
            "count_pct": 100 * len(members) / len(facts) if facts else None,
            "amount_pct": 100 * amount / total if total else None,
        })
    watch = [s for s in segments if SEGMENTS[s["name"]].watch]
    chosen = {c: f for c, f in facts.items() if not segment or f["segment"] == segment}
    people = Customer.objects.in_bulk(chosen)
    rows = [{
        "code": people[c].code, "name": people[c].name, "city": people[c].city, "agent": agents.get(c),
        "segment": f["segment"], "score": f["score"], "last": date_text(f["last"]), "days_since": (end - f["last"]).days,
        "frequency": f["frequency"], "monetary": f["monetary"], "amount": float(f["amount"] or 0),
    } for c, f in chosen.items()]
    rows.sort(key=lambda r: (-r["amount"], r["name"]))
    return {
        "as_of": date_text(end), "from": date_text(start + datetime.timedelta(days=1)) if start else None,
        "method": method, "years": settings.rfm_years,
        "measures": [t.as_dict() for t in definitions.RFM_MEASURES[method]], "limits": _limit_texts(limits),
        "scored": scored, "customers": len(facts), "amount": total,
        "watch": {"count": sum(s["count"] for s in watch), "amount": sum(s["amount"] for s in watch),
                  "segments": [s["name"] for s in watch]},
        "segments": segments, "segment": segment, "count": len(rows), "rows": rows,
    }
