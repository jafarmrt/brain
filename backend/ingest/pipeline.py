"""Clean, check and load sales lines into the warehouse.

    source.read()  →  normalise  →  validate  →  upsert dimensions  →  load facts
                                         ↓
                              DataQualityIssue rows (shown in the admin)
"""

import logging
from collections import defaultdict
from decimal import Decimal

import pandas as pd
from django.db import transaction
from django.utils import timezone

from core import jalali
from core.models import SiteSettings, UnitOfMeasure, ValueAlias
from core.normalize import is_missing, normalize_code, normalize_text
from targets.mapping import apply_all as apply_target_mappings
from warehouse.models import Agent, Customer, Product, SalesLine, SalesOrg

from .contract import RETURN_DOC_TYPES, ContractError
from .models import DataQualityIssue, ImportBatch

log = logging.getLogger(__name__)

TEXT_FIELDS = [
    "doc_type", "product_name", "level0", "level1", "level2", "level3", "level4", "level5",
    "product_status", "uom", "customer_name", "city", "agent", "customer_last_agent",
    "org", "channel", "section", "sales_group", "warehouse", "installer",
]
CODE_FIELDS = ["line_id", "invoice_no", "product_code", "customer_code"]
NUMBER_FIELDS = [
    "conv_factor", "qty", "qty2", "unit_price", "gross", "additions", "deductions",
    "net", "net_ex_tax", "unit_cost", "customer_since",
]
REQUIRED_FIELDS = [
    "line_id", "invoice_no", "date", "product_code", "customer_code", "org", "channel",
    "section", "qty", "gross", "net", "net_ex_tax",
]
ALIAS_FIELD_FOR = {f"level{i}": "level" for i in range(6)}
CHUNK = 5000


class IssueLog:
    def __init__(self):
        self.items = []

    def add(self, severity, code, message, count=0, samples=None):
        self.items.append((severity, code, message, int(count), list(samples or [])[:10]))

    @property
    def has_errors(self):
        return any(item[0] == "error" for item in self.items)

    @property
    def has_warnings(self):
        return any(item[0] == "warning" for item in self.items)

    def save(self, batch):
        DataQualityIssue.objects.bulk_create(
            DataQualityIssue(batch=batch, severity=s, code=c, message=m, count=n, samples=[str(x) for x in smp])
            for s, c, m, n, smp in self.items
        )


def _map_unique(series, func):
    """Apply func once per distinct value (fast on large, repetitive columns)."""
    uniques = series.dropna().unique()
    mapping = {value: func(value) for value in uniques}
    return series.map(lambda v: None if is_missing(v) else mapping.get(v))


def _aliases():
    table = defaultdict(dict)
    for alias in ValueAlias.objects.all():
        table[alias.field][alias.raw_value] = alias.canonical_value
    return table


def normalise(frame, issues):
    frame = frame.copy()
    aliases = _aliases()
    changed = 0
    for field in TEXT_FIELDS:
        if field not in frame:
            frame[field] = None
            continue
        before = frame[field]
        after = _map_unique(before, normalize_text)
        alias_map = aliases.get(ALIAS_FIELD_FOR.get(field, field))
        if alias_map:
            after = after.map(lambda v: alias_map.get(v, v) if v is not None else None)
        changed += int(((before.astype("string") != after.astype("string")) & after.notna()).sum())
        frame[field] = after
    if changed:
        issues.add("info", "normalised", "مقادیری که یکسان‌سازی شدند (ی/ک عربی، فاصله، ارقام، معادل‌ها)", changed)
    for field in CODE_FIELDS:
        frame[field] = _map_unique(frame[field], normalize_code) if field in frame else None
    for field in NUMBER_FIELDS:
        frame[field] = pd.to_numeric(frame[field], errors="coerce") if field in frame else float("nan")
    return frame


def _parse_date(value):
    try:
        jdate = jalali.parse(value)
    except (ValueError, TypeError):
        return None
    return (jdate.togregorian(), jdate.year, jdate.month, jdate.day)


def validate(frame, issues):
    parsed = _map_unique(frame["date"], _parse_date)
    bad_dates = parsed.isna() & frame["date"].notna()
    if bad_dates.any():
        issues.add("error", "bad_date", "تاریخ نامعتبر", bad_dates.sum(), frame.loc[bad_dates, "date"].unique())
    frame = frame.assign(parsed_date=parsed)

    missing = pd.Series(False, index=frame.index)
    for field in REQUIRED_FIELDS:
        column = "parsed_date" if field == "date" else field
        empty = frame[column].isna()
        if empty.any():
            issues.add("error", f"missing_{field}", f"ردیف بدون مقدار «{field}» کنار گذاشته شد", empty.sum())
        missing |= empty
    rejected = int(missing.sum())
    frame = frame[~missing]

    duplicated = frame["line_id"].duplicated(keep="last")
    if duplicated.any():
        issues.add("warning", "duplicate_line", "شناسه تکراری در فایل؛ آخرین ردیف نگه داشته شد",
                   duplicated.sum(), frame.loc[duplicated, "line_id"].unique())
        frame = frame[~duplicated]

    is_return = frame["doc_type"].isin(RETURN_DOC_TYPES)
    wrong_sign = (is_return & (frame["net"] > 0)) | (~is_return & (frame["net"] < 0))
    if wrong_sign.any():
        issues.add("warning", "sign_mismatch", "علامت مبلغ با نوع سند جور نیست", wrong_sign.sum(),
                   frame.loc[wrong_sign, "line_id"].unique())
    frame = frame.assign(is_return=is_return)

    for field in ("additions", "deductions"):
        frame[field] = frame[field].fillna(0)
    arithmetic = (frame["gross"] + frame["additions"] - frame["deductions"] - frame["net"]).abs() > 1
    if arithmetic.any():
        issues.add("warning", "amount_mismatch", "ناخالص + اضافات − کسورات با خالص برابر نیست",
                   arithmetic.sum(), frame.loc[arithmetic, "line_id"].unique())

    group_differs = frame["sales_group"].notna() & (frame["sales_group"] != frame["section"])
    if group_differs.any():
        issues.add("info", "group_differs", "«گروه فروش» با «بخش فروش» فرق دارد", group_differs.sum(),
                   frame.loc[group_differs, "sales_group"].unique())
    return frame, rejected


def _units(frame, issues):
    units = {u.name: u for u in UnitOfMeasure.objects.all()}
    for name in frame["uom"].dropna().unique():
        if name not in units:
            family = UnitOfMeasure.guess_family(name)
            units[name] = UnitOfMeasure.objects.create(name=name, family=family, needs_review=family == "other")
    # Rolls without a conversion factor cannot be turned into square metres.
    roll = frame["uom"].fillna("").str.startswith("رول")
    no_factor = roll & frame["conv_factor"].isna()
    for name in frame.loc[no_factor, "uom"].unique():
        unit = units[name]
        if unit.default_factor is None and not unit.needs_review:
            unit.needs_review = True
            unit.save(update_fields=["needs_review"])
    unresolved = no_factor & frame["uom"].map(lambda n: units[n].default_factor is None if n in units else True)
    if unresolved.any():
        issues.add("warning", "uom_no_factor",
                   "واحد «رول» بدون ضریب تبدیل؛ ضریب پیش‌فرض را در «واحدهای سنجش» وارد کنید",
                   unresolved.sum(), frame.loc[unresolved, "uom"].unique())
    return units


def _qty_base(row, units):
    unit = units.get(row.uom)
    if not is_missing(row.conv_factor) and row.conv_factor:
        return row.qty * row.conv_factor
    if unit is not None and unit.default_factor:
        return row.qty * unit.default_factor
    if not is_missing(row.qty2):
        return row.qty2
    return row.qty


def _upsert(model, key, records, fields):
    """Create missing rows and update changed ones; returns {key: instance}."""
    existing = {getattr(o, key): o for o in model.objects.filter(**{f"{key}__in": list(records)})}
    to_create, to_update = [], []
    for value, data in records.items():
        obj = existing.get(value)
        if obj is None:
            to_create.append(model(**{key: value}, **data))
        elif any(getattr(obj, f) != data[f] for f in fields):
            for f in fields:
                setattr(obj, f, data[f])
            to_update.append(obj)
    model.objects.bulk_create(to_create, batch_size=CHUNK)
    if to_update:
        model.objects.bulk_update(to_update, fields, batch_size=CHUNK)
    return {getattr(o, key): o for o in model.objects.filter(**{f"{key}__in": list(records)})}


def _text(value):
    return "" if is_missing(value) else str(value)


def load_dimensions(frame, units, settings):
    services = settings.service_level0_set()
    last = frame.sort_values("parsed_date").groupby("product_code").tail(1)
    products = _upsert(
        Product, "code",
        {
            r.product_code: {
                "name": _text(r.product_name) or r.product_code,
                **{f"level{i}": _text(getattr(r, f"level{i}")) for i in range(6)},
                "uom": units.get(r.uom),
                "is_active": _text(r.product_status).lower() != "discontinue",
                "kind": "service" if _text(r.level0) in services else "product",
            }
            for r in last.itertuples()
        },
        ["name", "level0", "level1", "level2", "level3", "level4", "level5", "uom", "is_active", "kind"],
    )
    last = frame.sort_values("parsed_date").groupby("customer_code").tail(1)
    customers = _upsert(
        Customer, "code",
        {
            r.customer_code: {
                "name": _text(r.customer_name) or r.customer_code,
                "since_year": None if is_missing(r.customer_since) else int(r.customer_since),
                "city": _text(r.city),
                "last_agent": _text(r.customer_last_agent),
            }
            for r in last.itertuples()
        },
        ["name", "since_year", "city", "last_agent"],
    )
    agents = _upsert(Agent, "name", {name: {} for name in frame["agent"].dropna().unique()}, [])
    orgs = {}
    for org, channel, section in frame[["org", "channel", "section"]].drop_duplicates().itertuples(index=False):
        orgs[(org, channel, section)], _ = SalesOrg.objects.get_or_create(org=org, channel=channel, section=section)
    return products, customers, agents, orgs


def _decimal(value):
    return Decimal(str(round(float(value), 4)))


def _int(value):
    return None if is_missing(value) else int(round(float(value)))


def build_lines(frame, units, products, customers, agents, orgs, batch):
    for r in frame.itertuples():
        greg, jy, jm, jd = r.parsed_date
        yield SalesLine(
            line_id=r.line_id, invoice_no=r.invoice_no, is_return=bool(r.is_return),
            date=greg, jyear=jy, jmonth=jm, jday=jd,
            product=products[r.product_code], customer=customers[r.customer_code],
            agent=agents.get(r.agent) if not is_missing(r.agent) else None,
            sales_org=orgs[(r.org, r.channel, r.section)],
            city=_text(r.city), warehouse=_text(r.warehouse), installer=_text(r.installer),
            qty=_decimal(r.qty), qty_base=_decimal(_qty_base(r, units)),
            unit_price=_int(r.unit_price), gross=_int(r.gross), additions=_int(r.additions) or 0,
            deductions=_int(r.deductions) or 0, net=_int(r.net), net_ex_tax=_int(r.net_ex_tax),
            unit_cost=None if is_missing(r.unit_cost) else float(r.unit_cost),
            batch=batch,
        )


def coverage_issues(frame, issues, settings):
    services = settings.service_level0_set()
    goods = frame[~frame["level0"].isin(services)]
    if goods.empty:
        return
    covered = goods["unit_cost"].notna()
    pct_lines = 100 * covered.mean()
    total = goods["net_ex_tax"].abs().sum()
    pct_amount = 100 * goods.loc[covered, "net_ex_tax"].abs().sum() / total if total else 0
    severity = "warning" if pct_amount < settings.cost_coverage_warning_pct else "info"
    issues.add(severity, "cost_coverage",
               f"بهای تمام‌شده برای {pct_lines:.0f}٪ اقلام کالا ({pct_amount:.0f}٪ مبلغ) ثبت شده؛ "
               "سود و حاشیه فقط برای همین بخش قابل محاسبه است", int(covered.sum()))


def mapping_issues(issues):
    unmapped_orgs = SalesOrg.objects.filter(target_unit__isnull=True)
    if unmapped_orgs.exists():
        issues.add("info", "unmapped_org", "ترکیب‌های شعبه/کانال/بخش بدون واحد هدف",
                   unmapped_orgs.count(), [str(o) for o in unmapped_orgs[:10]])
    unmapped = Product.objects.filter(target_group__isnull=True, kind="product")
    if unmapped.exists():
        issues.add("info", "unmapped_product", "کالاهای بدون گروه کالای هدف", unmapped.count(),
                   unmapped.values_list("name", flat=True)[:10])


def run_import(source, *, mode="upsert", user=None, file_name=""):
    """Run one import and return the ImportBatch (its issues explain the result)."""
    batch = ImportBatch.objects.create(
        source=source.name, mode=mode, file_name=file_name, status="running", created_by=user,
    )
    issues = IssueLog()
    try:
        frame = source.read()
        batch.rows_read = len(frame)
        frame = normalise(frame, issues)
        frame, rejected = validate(frame, issues)
        batch.rows_rejected = rejected
        if frame.empty:
            raise ContractError("هیچ ردیف معتبری در فایل نبود.")
        settings = SiteSettings.load()
        with transaction.atomic():
            units = _units(frame, issues)
            products, customers, agents, orgs = load_dimensions(frame, units, settings)
            dates = frame["parsed_date"].map(lambda d: d[0])
            batch.date_from, batch.date_to = dates.min(), dates.max()
            if mode == "replace_range":
                deleted, _ = SalesLine.objects.filter(date__range=(batch.date_from, batch.date_to)).delete()
            else:
                deleted = 0
                ids = list(frame["line_id"])
                for i in range(0, len(ids), CHUNK):
                    deleted += SalesLine.objects.filter(line_id__in=ids[i:i + CHUNK]).delete()[0]
            batch.rows_replaced = deleted
            lines = list(build_lines(frame, units, products, customers, agents, orgs, batch))
            SalesLine.objects.bulk_create(lines, batch_size=CHUNK)
            batch.rows_loaded = len(lines)
            apply_target_mappings()
        coverage_issues(frame, issues, settings)
        mapping_issues(issues)
        batch.status = "warning" if (issues.has_warnings or issues.has_errors) else "success"
        batch.message = f"{batch.rows_loaded} ردیف بارگذاری شد."
    except ContractError as exc:
        batch.status = "failed"
        batch.message = str(exc)
        issues.add("error", "contract", str(exc))
    except Exception as exc:  # keep a record of unexpected failures too
        log.exception("Import failed")
        batch.status = "failed"
        batch.message = f"خطای پیش‌بینی‌نشده: {exc}"
    batch.finished_at = timezone.now()
    batch.save()
    issues.save(batch)
    return batch
