"""Clean, check and load sales lines into the warehouse.

    source.read()  →  normalise  →  validate  →  upsert dimensions  →  load facts
                                         ↓
                              DataQualityIssue rows (shown in the admin)
"""

import datetime
import logging
from collections import defaultdict
from decimal import Decimal

import pandas as pd
from django.db import transaction
from django.db.models import Max
from django.utils import timezone

from core import jalali
from core.models import SiteSettings, UnitOfMeasure, ValueAlias
from core.normalize import is_missing, normalize_code, normalize_text, parse_number
from targets.mapping import apply_all as apply_target_mappings
from warehouse.models import Agent, Customer, Product, SalesLine, SalesOrg

from .contract import BY_FIELD, RETURN_DOC_TYPES, SALE_DOC_TYPES, ContractError
from .locks import wait_for_other_loads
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
# Blank means zero, but text that is not a number must never be read as zero.
ZERO_IF_BLANK = ["additions", "deductions"]
ALIAS_FIELD_FOR = {f"level{i}": "level" for i in range(6)}
CHUNK = 5000


class ConfirmationNeeded(ContractError):
    """The import would delete more than expected; nothing has been changed."""


def _label(field):
    column = BY_FIELD.get(field)
    return column.source if column else field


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
    unreadable = {}
    for field in NUMBER_FIELDS:
        if field not in frame:
            frame[field] = float("nan")
            continue
        frame[field], bad = _numbers(frame[field])
        if bad:
            required = field in REQUIRED_FIELDS or field in ZERO_IF_BLANK
            issues.add(
                "error" if required else "warning", f"bad_number_{field}",
                f"مقدار ستون «{_label(field)}» عدد نیست؛ "
                + ("ردیف کنار گذاشته شد" if required else "خالی در نظر گرفته شد"),
                len(bad), sorted({str(v) for v in bad.values()}),
            )
            unreadable[field] = list(bad)
    return frame, unreadable


def _numbers(series):
    """(numeric series, {index: original value} of cells that are not numbers)."""
    numeric = pd.to_numeric(series, errors="coerce").astype("float64")
    numeric = numeric.where(numeric.abs() != float("inf"))
    bad = {}
    for index, value in series[numeric.isna() & series.notna()].items():
        try:
            number = parse_number(value)
        except ValueError:
            bad[index] = value
            continue
        if number is not None:
            numeric.at[index] = number
    return numeric, bad


def _parse_date(value):
    try:
        jdate = jalali.parse(value)
    except (ValueError, TypeError):
        return None
    return (jdate.togregorian(), jdate.year, jdate.month, jdate.day)


def validate(frame, issues, unreadable, settings):
    """Reject rows that cannot be loaded; unreadable: {field: rows whose value is not a number}."""
    parsed = _map_unique(frame["date"], _parse_date)
    bad_dates = parsed.isna() & frame["date"].notna()
    if bad_dates.any():
        issues.add("error", "bad_date", "تاریخ نامعتبر", bad_dates.sum(), frame.loc[bad_dates, "date"].unique())
    # One mistyped year would move "today" for every report and widen the
    # range that «جایگزینی بازه» deletes, so impossible dates never get in.
    latest = timezone.localdate() + datetime.timedelta(days=settings.future_days_allowed)
    impossible = parsed.map(lambda d: d is not None and not is_missing(d)
                            and (d[0] > latest or d[1] < settings.earliest_year)).astype(bool)
    if impossible.any():
        issues.add("error", "date_out_of_range",
                   f"تاریخ دیرتر از امروز یا پیش از سال {settings.earliest_year}؛ ردیف کنار گذاشته شد",
                   impossible.sum(), frame.loc[impossible, "date"].unique())
    frame = frame.assign(parsed_date=parsed.where(~impossible, None))

    known_type = frame["doc_type"].isin(SALE_DOC_TYPES | RETURN_DOC_TYPES)
    if not known_type.all():
        names = ["(خالی)" if is_missing(name) else name for name in frame.loc[~known_type, "doc_type"].unique()]
        issues.add("error", "unknown_doc_type",
                   "نوع سند نه «فاکتور» است نه «فاکتور برگشتی»؛ ردیف کنار گذاشته شد", (~known_type).sum(), names)

    missing = ~known_type
    for field in ZERO_IF_BLANK:
        missing |= frame.index.isin(unreadable.get(field, []))
    for field in REQUIRED_FIELDS:
        column = "parsed_date" if field == "date" else field
        empty = frame[column].isna()
        blank = frame[field].isna() & ~frame.index.isin(unreadable.get(field, []))
        if blank.any():
            issues.add("error", f"missing_{field}", f"ردیف بدون مقدار «{_label(field)}» کنار گذاشته شد", blank.sum())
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

    for field in ZERO_IF_BLANK:
        frame[field] = frame[field].fillna(0)
    arithmetic = (frame["gross"] + frame["additions"] - frame["deductions"] - frame["net"]).abs() > 1
    if arithmetic.any():
        issues.add("warning", "amount_mismatch", "ناخالص + اضافات − کسورات با خالص برابر نیست",
                   arithmetic.sum(), frame.loc[arithmetic, "line_id"].unique())

    _check_consistency(frame, issues)

    group_differs = frame["sales_group"].notna() & (frame["sales_group"] != frame["section"])
    if group_differs.any():
        issues.add("info", "group_differs", "«گروه فروش» با «بخش فروش» فرق دارد", group_differs.sum(),
                   frame.loc[group_differs, "sales_group"].unique())
    return frame, rejected


def _check_consistency(frame, issues):
    """Warnings about values that load fine but would distort a report."""
    # Net excl. tax lies between "gross − deductions" (all additions are tax)
    # and the net amount (no tax); returns mirror this below zero.
    before_tax = frame["gross"] - frame["deductions"]
    low = before_tax.combine(frame["net"], min) - 1
    high = before_tax.combine(frame["net"], max) + 1
    checks = [
        ("ex_tax_mismatch", (frame["net_ex_tax"] < low) | (frame["net_ex_tax"] > high),
         "«خالص بدون مالیات» با ناخالص، کسورات و خالص جور نیست"),
        ("qty_sign_mismatch", (frame["is_return"] & (frame["qty"] > 0)) | (~frame["is_return"] & (frame["qty"] < 0)),
         "علامت مقدار با نوع سند جور نیست"),
        ("factor_mismatch",
         (frame["qty"] * frame["conv_factor"] - frame["qty2"]).abs() > 0.01 * frame["qty2"].abs() + 0.01,
         "مقدار × ضریب تبدیل با «مقدار 2» برابر نیست؛ مقدار × ضریب به کار رفت"),
        ("missing_level0", frame["level0"].isna(), "ردیف بدون «سطح صفر»؛ کالا حساب شد، نه خدمات"),
        ("missing_uom", frame["uom"].isna(), "ردیف بدون «واحد سنجش»؛ در جمع مقدارها نمی‌آید"),
    ]
    for code, mask, message in checks:
        if mask.any():
            issues.add("warning", code, message, mask.sum(), frame.loc[mask, "line_id"].unique())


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


def _upsert(model, key, records, fields, keep=()):
    """Create missing rows and update changed ones; returns {key: instance}.

    Existing rows whose key is in `keep` are left as they are.
    """
    existing = {getattr(o, key): o for o in model.objects.filter(**{f"{key}__in": list(records)})}
    to_create, to_update = [], []
    for value, data in records.items():
        obj = existing.get(value)
        if obj is None:
            to_create.append(model(**{key: value}, **data))
        elif value not in keep and any(getattr(obj, f) != data[f] for f in fields):
            for f in fields:
                setattr(obj, f, data[f])
            to_update.append(obj)
    model.objects.bulk_create(to_create, batch_size=CHUNK)
    if to_update:
        model.objects.bulk_update(to_update, fields, batch_size=CHUNK)
    return {getattr(o, key): o for o in model.objects.filter(**{f"{key}__in": list(records)})}


def _text(value):
    return "" if is_missing(value) else str(value)


def _newer_in_warehouse(lookup, last):
    """Codes whose latest stored invoice is later than the latest one in the file.

    Loading an old year must not bring back old names and product groups.
    """
    in_file = {getattr(r, lookup.replace("__", "_")): r.parsed_date[0] for r in last.itertuples()}
    stored = (
        SalesLine.objects.filter(**{f"{lookup}__in": list(in_file)})
        .order_by().values_list(lookup).annotate(latest=Max("date"))
    )
    return {code for code, latest in stored if latest > in_file[code]}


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
        keep=_newer_in_warehouse("product__code", last),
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
        keep=_newer_in_warehouse("customer__code", last),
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
            qty=_decimal(r.qty), uom=units.get(r.uom),
            conv_factor=None if is_missing(r.conv_factor) or not r.conv_factor else float(r.conv_factor),
            qty2=None if is_missing(r.qty2) else _decimal(r.qty2), qty_base=_decimal(_qty_base(r, units)),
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
    covered = goods["unit_cost"].notna() & (goods["unit_cost"] != 0)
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


def _missing_from_source(date_from, date_to, present):
    """(lines stored in the period, {line id: branch} of those not in `present`)."""
    stored = SalesLine.objects.filter(date__range=(date_from, date_to))
    lines = {line_id: org for line_id, org in stored.values_list("line_id", "sales_org__org")}
    return len(lines), {line_id: org for line_id, org in lines.items() if line_id not in present}


def _check_replace(frame, batch, issues, settings, confirmed, present, unidentified):
    """Lines «جایگزینی بازه» must delete; stops before deleting suspiciously many.

    present: ids the source delivered. unidentified: rows that may be one of
    the missing lines but cannot be matched to it.
    """
    stored, missing = _missing_from_source(batch.date_from, batch.date_to, present)
    if not missing:
        return []
    issues.add("info", "lines_missing", "اقلامی که در این بازه بودند و در داده تازه نیستند",
               len(missing), sorted(missing))
    if confirmed:
        return list(missing)
    reasons = []
    other_orgs = sorted(set(missing.values()) - set(frame["org"]))
    if other_orgs:
        reasons.append("داده تازه برای این شعبه‌ها ردیفی ندارد: " + "، ".join(other_orgs))
    if unidentified:
        reasons.append(f"{unidentified} ردیف خطا داشت و کنار گذاشته شد")
    pct = 100 * len(missing) / stored
    if pct > settings.replace_max_missing_pct:
        reasons.append(f"{pct:.0f}٪ اقلام موجود این بازه در داده تازه نیست")
    if reasons:
        first, last = (jalali.parse(d).strftime("%Y/%m/%d") for d in (batch.date_from, batch.date_to))
        again = ("در پنل مدیریت «به‌روزرسانی از راهکاران» را با «حذف را تأیید می‌کنم» اجرا کنید"
                 if batch.source == "rahkaran" else "دوباره بارگذاری کنید و «حذف را تأیید می‌کنم» را بزنید")
        raise ConfirmationNeeded(
            f"برای جلوگیری از حذف ناخواسته چیزی تغییر نکرد. با این داده {len(missing)} قلم بین {first} و {last} "
            f"حذف می‌شود ({'؛ '.join(reasons)}). اگر درست است، {again}."
        )
    return list(missing)


def _delete_lines(line_ids):
    deleted = 0
    for i in range(0, len(line_ids), CHUNK):
        deleted += SalesLine.objects.filter(line_id__in=line_ids[i:i + CHUNK]).delete()[0]
    return deleted


def _load(frame, batch, issues, settings, *, mode, window, confirm_delete, present, unidentified):
    """Write the checked rows; everything or nothing."""
    with transaction.atomic():
        wait_for_other_loads()
        if window:
            batch.date_from, batch.date_to = window
        else:
            dates = frame["parsed_date"].map(lambda d: d[0])
            batch.date_from, batch.date_to = dates.min(), dates.max()
        missing = []
        if mode == "replace_range":
            missing = _check_replace(frame, batch, issues, settings, confirm_delete, present, unidentified)
        # Also by id: a line may have moved here from a date outside the range.
        batch.rows_replaced = _delete_lines(missing + list(frame["line_id"]))
        if frame.empty:
            return
        units = _units(frame, issues)
        products, customers, agents, orgs = load_dimensions(frame, units, settings)
        lines = list(build_lines(frame, units, products, customers, agents, orgs, batch))
        SalesLine.objects.bulk_create(lines, batch_size=CHUNK)
        batch.rows_loaded = len(lines)
        apply_target_mappings()
        if mode == "upsert":
            _, extra = _missing_from_source(batch.date_from, batch.date_to, present)
            orgs_in_file = set(frame["org"])
            extra = [line_id for line_id, org in extra.items() if org in orgs_in_file]
            if extra:
                issues.add("info", "lines_not_in_file",
                           "اقلام همین بازه و همین شعبه‌ها که در سامانه هستند ولی در فایل نیستند. اگر در راهکاران حذف "
                           "شده‌اند، فایل کامل بازه را با روش «جایگزینی کامل بازه تاریخ» بارگذاری کنید",
                           len(extra), sorted(extra))


def run_import(source, *, mode="upsert", user=None, file_name="", confirm_delete=False, job="upload", batch=None):
    """Run one import and return the ImportBatch (its issues explain the result).

    confirm_delete: allow «جایگزینی بازه» to delete more than the safety limits.
    batch: a queued ImportBatch to run instead of creating a new one.
    """
    if batch is None:
        batch = ImportBatch.objects.create(
            source=source.name, mode=mode, file_name=file_name, status="running", created_by=user,
            job=job, confirm_delete=confirm_delete,
        )
    window = source.window
    issues = IssueLog()
    try:
        settings = SiteSettings.load()
        frame = source.read()
        batch.rows_read = len(frame)
        present, unidentified = set(), 0
        if batch.rows_read:
            frame, unreadable = normalise(frame, issues)
            if window:
                # The source delivered the whole period, so a stored line is
                # gone only if its id is not there, or is there as a document
                # that is no sale. One rejected for an unreadable value keeps
                # its last good version.
                sale = frame["doc_type"].isna() | frame["doc_type"].isin(SALE_DOC_TYPES | RETURN_DOC_TYPES)
                present = set(frame.loc[sale, "line_id"].dropna())
                unidentified = int(frame["line_id"].isna().sum())
            frame, batch.rows_rejected = validate(frame, issues, unreadable, settings)
            if not window:
                present, unidentified = set(frame["line_id"]), batch.rows_rejected
        if frame.empty and (batch.rows_read or not window):
            raise ContractError("هیچ ردیف معتبری در داده نبود.")
        _load(frame, batch, issues, settings, mode=mode, window=window, confirm_delete=confirm_delete,
              present=present, unidentified=unidentified)
        if not frame.empty:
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
