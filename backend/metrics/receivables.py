"""What customers owe: how much, who, and roughly for how long.

The source gives one balance per customer, without due dates. The age is
estimated from the invoices: payments settle the oldest invoice first, so what
is still owed belongs to the latest ones.
"""

import datetime
from collections import defaultdict

from django.db.models import Count, Max, Sum

from core.access import sees_everything
from core.models import SiteSettings
from warehouse.models import Receivable, SalesLine

from . import definitions, query
from .customers import YEAR, date_text

SIDES = {"debit": 1, "credit": -1}


def _own_customers(user):
    """Codes of customers whose every purchase this user may see.

    A balance is not split by branch, so one that may belong partly to another
    branch is left out.
    """
    mine = dict(query.scoped_lines(user).values_list("customer__code").annotate(n=Count("id")).order_by())
    total = dict(SalesLine.objects.filter(customer__code__in=list(mine))
                 .values_list("customer__code").annotate(n=Count("id")).order_by())
    return {code for code, n in mine.items() if total[code] == n}


def unpaid_invoices(days, balance):
    """[(date, amount)] that `balance` consists of, the latest first; date None for what no invoice explains.

    days: [(date, net amount of that day)] from old to new. A day with more
    returned than sold takes its amount off the purchases just before it.
    """
    open_days = []
    for day, amount in days:
        if amount > 0:
            open_days.append([day, amount])
            continue
        back = -amount
        while back > 0 and open_days:
            taken = min(back, open_days[-1][1])
            open_days[-1][1] -= taken
            back -= taken
            if open_days[-1][1] <= 0:
                open_days.pop()
    parts, left = [], balance
    for day, amount in reversed(open_days):
        if left <= 0:
            break
        parts.append((day, min(left, amount)))
        left -= min(left, amount)
    if left > 0:
        parts.append((None, left))
    return parts


def _bucket(age):
    return next(b.name for b in definitions.RECEIVABLE_AGES if age is not None and (b.days is None or age <= b.days))


def overview(user, params, side="debit"):
    """Totals, ages and agents of what is owed, and the customers of one side, the largest first."""
    if side not in SIDES:
        raise KeyError(f"نوع مانده ناشناخته: {side}")
    as_of = Receivable.objects.aggregate(d=Max("as_of"))["d"]
    if as_of is None:
        return {"as_of": None}
    settings = SiteSettings.load()
    balances = Receivable.objects.filter(as_of=as_of).exclude(balance=0)
    limited = not sees_everything(user)
    if limited:
        balances = balances.filter(code__in=_own_customers(user))
    options = sorted({a for a in balances.values_list("agent", flat=True) if a})
    agents = query.values_of(params.get("agent"))
    if agents:
        balances = balances.filter(agent__in=agents)
    balances = list(balances)

    # The balance includes tax and services, so the invoices it is compared with do too.
    lines = query.scoped_lines(user).filter(date__lte=as_of)
    days = defaultdict(list)
    debtors = [b.code for b in balances if b.balance > 0]
    for code, day, amount in (lines.filter(customer__code__in=debtors).values_list("customer__code", "date")
                              .annotate(a=Sum("net")).order_by("date")):
        days[code].append((day, int(amount or 0)))
    codes = [b.code for b in balances]
    last = dict(lines.filter(customer__code__in=codes, is_return=False)
                .values_list("customer__code").annotate(d=Max("date")).order_by())
    recent = lines.filter(date__gt=as_of - YEAR)
    year = dict(recent.filter(customer__code__in=codes).values_list("customer__code").annotate(a=Sum("net")).order_by())

    ages = {b.name: {"amount": 0, "count": 0} for b in (*definitions.RECEIVABLE_AGES, definitions.UNKNOWN_AGE)}
    per_agent = defaultdict(lambda: {"count": 0, "owed": 0, "old": 0, "credit": 0})
    rows, owed, credit, old_total = [], 0, 0, 0
    for b in balances:
        oldest, old, seen = None, 0, set()
        if b.balance > 0:
            owed += b.balance
            for day, amount in unpaid_invoices(days[b.code], b.balance):
                age = (as_of - day).days if day else None
                name = _bucket(age) if day else definitions.UNKNOWN_AGE.name
                ages[name]["amount"] += amount
                seen.add(name)
                oldest = age
                if age is None or age > settings.receivable_old_days:
                    old += amount
            for name in seen:
                ages[name]["count"] += 1
            old_total += old
        else:
            credit -= b.balance
        agent = per_agent[b.agent]
        agent["count"] += b.balance > 0
        agent["owed"] += max(b.balance, 0)
        agent["credit"] += max(-b.balance, 0)
        agent["old"] += old
        if b.balance * SIDES[side] > 0:
            bought = last.get(b.code)
            rows.append({
                "code": b.code, "name": b.name, "agent": b.agent or None, "balance": abs(b.balance),
                "known": b.code in last,  # has invoices in brain, so there is a customer file to open
                "oldest_days": oldest, "unexplained": definitions.UNKNOWN_AGE.name in seen, "old_amount": old,
                "last": date_text(bought), "days_since": (as_of - bought).days if bought else None,
                "year_amount": int(year.get(b.code) or 0),
            })
    rows.sort(key=lambda r: (-r["balance"], r["name"]))
    whole = owed if side == "debit" else credit
    running = 0
    for r in rows:
        running += r["balance"]
        r["share_pct"] = 100 * r["balance"] / whole
        r["running_pct"] = 100 * running / whole
    sold = None
    if not agents:
        sold = int(recent.aggregate(a=Sum("net"))["a"] or 0)
    return {
        "as_of": date_text(as_of), "side": side, "limited": limited, "old_days": settings.receivable_old_days,
        "owed": owed, "credit": credit, "net": owed - credit, "old_amount": old_total,
        "old_pct": 100 * old_total / owed if owed else None,
        "collection_days": YEAR.days * owed / sold if sold and sold > 0 and not limited else None,
        "debtors": sum(b.balance > 0 for b in balances), "creditors": sum(b.balance < 0 for b in balances),
        "ages": [{**b.as_dict(), **ages[b.name]} for b in (*definitions.RECEIVABLE_AGES, definitions.UNKNOWN_AGE)],
        "agents": sorted(({"agent": a or None, "label": a or query.UNKNOWN_LABEL, **v} for a, v in per_agent.items()),
                         key=lambda r: (-r["owed"], r["label"])),
        "agent_options": options, "count": len(rows), "rows": rows,
    }
