"""Load sales targets from an Excel file: all rows or none.

One row per target. The headers of the current target report are accepted as
well as this app's own names; `COLUMNS` lists both.
"""

from collections import defaultdict
from dataclasses import dataclass, field

import pandas as pd
from django.db import transaction

from core.models import ValueAlias
from core.normalize import normalize_text, parse_number
from warehouse.models import Agent, SalesOrg

from .models import ProductGroup, Target, TargetUnit

COLUMNS = {
    "year": ["سال"],
    "month": ["ماه"],
    "target_unit": ["واحد هدف", "تیم فروش"],
    "product_group": ["گروه کالای هدف", "گروه کالا"],
    "org": ["سازمان فروش"],
    "agent": ["واسط فروش", "BrokerName"],
    "amount": ["هدف مبلغ", "مبلغ هدف"],
    "quantity": ["هدف مقدار", "مقدار هدف"],
}
# What a row without an agent means when the same scope also has agent rows.
NO_AGENT_CHOICES = [
    ("", "نمی‌دانم؛ اگر چنین ردیفی بود متوقف شو"),
    ("total", "هدف کل همان بخش است و هدف واسط‌ها جزئی از آن"),
    ("rest", "سهم تقسیم‌نشده است و با هدف واسط‌ها جمع می‌شود"),
]
MAX_ERRORS = 15


class TargetImportError(Exception):
    def __init__(self, errors):
        super().__init__("\n".join(errors))
        self.errors = errors


@dataclass
class Result:
    created: int = 0
    updated: int = 0
    unchanged: int = 0
    not_in_file: int = 0  # targets of the same years that the file leaves out
    new_agents: list = field(default_factory=list)


def _read(path):
    frame = pd.read_excel(path, dtype=object)
    by_header = {normalize_text(name): key for key, names in COLUMNS.items() for name in names}
    columns = {}
    for header in frame.columns:
        key = by_header.get(normalize_text(header))
        if key is None:
            continue
        if key in columns:
            raise TargetImportError([f"دو ستون برای «{COLUMNS[key][0]}» در فایل هست."])
        columns[key] = header
    missing = [] if "year" in columns else ["سال"]
    if not {"amount", "quantity"} & set(columns):
        missing.append("مبلغ هدف یا مقدار هدف")
    if missing:
        raise TargetImportError(["ستون‌های لازم در فایل نیست: " + "، ".join(missing)])
    frame = frame.dropna(how="all")
    return [
        (index + 2, {key: row[header] for key, header in columns.items()})  # +2: header row, counting from 1
        for index, row in frame.iterrows()
    ]


def _whole(value, low, high):
    number = parse_number(value)
    if number is None:
        return None
    if number != int(number) or not low <= number <= high:
        raise ValueError
    return int(number)


def _named(model):
    return {normalize_text(o.name): o for o in model.objects.all()}


def import_targets(path, *, no_agent=""):
    """Create or update targets from an Excel file; raises TargetImportError."""
    rows = _read(path)
    units, groups, agents = _named(TargetUnit), _named(ProductGroup), _named(Agent)
    orgs = set(SalesOrg.objects.values_list("org", flat=True))
    aliases = {(a.field, a.raw_value): a.canonical_value for a in ValueAlias.objects.filter(field__in=["agent", "org"])}
    errors, unknown, parsed, new_agents = [], defaultdict(set), {}, set()

    for line, row in rows:
        try:
            year = _whole(row.get("year"), 1300, 1500)
            month = _whole(row.get("month"), 1, 12)
            if year is None:
                raise ValueError
        except ValueError:
            errors.append(f"ردیف {line}: سال یا ماه نامعتبر است.")
            continue
        try:
            amount, quantity = parse_number(row.get("amount")), parse_number(row.get("quantity"))
        except ValueError:
            errors.append(f"ردیف {line}: مبلغ یا مقدار هدف عدد نیست.")
            continue
        if amount is None and quantity is None:
            errors.append(f"ردیف {line}: نه مبلغ دارد نه مقدار.")
            continue
        if min(amount or 0, quantity or 0) < 0:
            errors.append(f"ردیف {line}: هدف منفی است.")
            continue
        unit, group, org, agent = (normalize_text(row.get(k)) for k in ("target_unit", "product_group", "org", "agent"))
        agent, org = aliases.get(("agent", agent), agent), aliases.get(("org", org), org)
        for name, known, label in ((unit, units, "واحد هدف"), (group, groups, "گروه کالای هدف"), (org, orgs, "سازمان فروش")):
            if name and name not in known:
                unknown[label].add(name)
        if agent and agent not in agents:
            new_agents.add(agent)
        key = (year, month, unit, group, org or "", agent)
        if key in parsed:
            errors.append(f"ردیف {line}: همین دوره و همین ترکیب در ردیف {parsed[key][0]} هم آمده است.")
            continue
        parsed[key] = (line, amount, quantity)

    for label, names in unknown.items():
        errors.append(f"«{label}» تعریف‌نشده: " + "، ".join(sorted(names)) + ". اول در پنل مدیریت تعریف کنید.")
    if not parsed and not errors:
        errors.append("هیچ ردیفی در فایل نبود.")
    _split_no_agent(parsed, no_agent, errors)
    if errors:
        more = len(errors) - MAX_ERRORS
        raise TargetImportError(errors[:MAX_ERRORS] + ([f"و {more} خطای دیگر."] if more > 0 else []))
    return _save(parsed, units, groups, agents, new_agents)


def _split_no_agent(parsed, no_agent, errors):
    """Settle rows without an agent whose scope also has rows with one."""
    with_agent = defaultdict(list)
    for key in parsed:
        if key[-1]:
            with_agent[key[:-1]].append(key)
    mixed = [key for key in parsed if not key[-1] and key[:-1] in with_agent]
    if not mixed or no_agent == "total":
        return
    if no_agent != "rest":
        errors.append(
            f"در {len(mixed)} ترکیب، هم هدف واسط‌ها آمده و هم ردیفی بدون واسط (مثلاً ردیف {parsed[mixed[0]][0]}). "
            "در فرم بگویید ردیف بدون واسط هدف کل است یا سهم تقسیم‌نشده."
        )
        return
    for key in mixed:
        line, *totals = parsed[key]
        for i in range(2):
            parts = [parsed[k][1 + i] for k in with_agent[key[:-1]]]
            values = [v for v in [totals[i], *parts] if v is not None]
            totals[i] = sum(values) if values else None
        parsed[key] = (line, *totals)


@transaction.atomic
def _save(parsed, units, groups, agents, new_agents):
    result = Result(new_agents=sorted(new_agents))
    for name in result.new_agents:
        agents[name] = Agent.objects.create(name=name)
    years = {key[0] for key in parsed}
    existing = {
        (t.year, t.month, t.target_unit_id, t.product_group_id, t.org, t.agent_id): t
        for t in Target.objects.filter(year__in=years)
    }
    create, update, seen = [], [], set()
    for (year, month, unit, group, org, agent), (_, amount, quantity) in parsed.items():
        amount = None if amount is None else round(amount)
        quantity = None if quantity is None else round(quantity, 2)
        unit, group, agent = (units[unit] if unit else None, groups[group] if group else None,
                              agents[agent] if agent else None)
        key = (year, month, unit and unit.pk, group and group.pk, org, agent and agent.pk)
        seen.add(key)
        target = existing.get(key)
        if target is None:
            create.append(Target(year=year, month=month, target_unit=unit, product_group=group, org=org,
                                 agent=agent, amount=amount, quantity=quantity))
            continue
        new_amount = target.amount if amount is None else amount
        new_quantity = target.quantity if quantity is None else quantity
        same_quantity = new_quantity is target.quantity or (
            target.quantity is not None and float(new_quantity) == float(target.quantity))
        if new_amount == target.amount and same_quantity:
            result.unchanged += 1
            continue
        target.amount, target.quantity = new_amount, new_quantity
        update.append(target)
    Target.objects.bulk_create(create, batch_size=1000)
    Target.objects.bulk_update(update, ["amount", "quantity"], batch_size=1000)
    result.created, result.updated = len(create), len(update)
    result.not_in_file = len(set(existing) - seen)
    return result
