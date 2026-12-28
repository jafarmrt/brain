"""Keep the warehouse up to date with Rahkaran.

Jobs (ImportBatch.job):
    window   re-read the last N days, so edits and returns are not missed
    nightly  the same, then compare every month's totals with Rahkaran and
             re-read the months that differ
    full     re-read every year, then compare; the first load is one of these

Requests from the interface only queue a batch. The scheduler process
(`manage.py run_scheduler`) runs them, one at a time.
"""

import datetime
import logging

from django.db import transaction
from django.db.models import Count, F, FloatField, Q, Sum
from django.db.models.functions import Cast
from django.utils import timezone

from core import jalali
from core.models import SiteSettings
from warehouse.models import SalesLine

from . import rahkaran
from .contract import ContractError
from .locks import sync_lock
from .models import DataQualityIssue, ImportBatch, MonthCheck, SchedulerState
from .pipeline import run_import
from .rahkaran import RahkaranSource, Totals

log = logging.getLogger(__name__)

JOBS = ("window", "nightly", "full")
LOADED = ("success", "warning")
FIRST_RETRY = datetime.timedelta(minutes=15)
NIGHTLY_ATTEMPTS = 4
# A full reload that was missed (server off) waits for the next night.
NIGHT_LENGTH = datetime.timedelta(hours=4)
# Months re-read in one night; more than this means something else is wrong.
MAX_REPAIRS = 24
SEEN_RECENTLY = datetime.timedelta(minutes=2)
LONGEST_STEP = datetime.timedelta(hours=1)


class NotNow(Exception):
    """A manual refresh is refused; the message says why."""


# --- Running a job ---------------------------------------------------------

def _last_day(settings):
    return timezone.localdate() + datetime.timedelta(days=settings.future_days_allowed)


def _import(view, first, last, **options):
    heartbeat()
    return run_import(RahkaranSource(view, first, last), mode="replace_range", **options)


def _import_years(view, batch, settings, last):
    """Re-read every year; the queued batch itself takes the last one."""
    months, _ = rahkaran.by_month(view.daily_totals(), settings.earliest_year, last)
    if not months:
        raise ContractError("view فروش هیچ ردیفی با تاریخ معتبر ندارد.")
    current = jalali.parse(last).year
    for year in range(min(months)[0], current):
        part = _import(view, *jalali.year_bounds(year), job="year", user=batch.created_by,
                       confirm_delete=batch.confirm_delete)
        if part.status == "failed":
            raise ContractError(f"بازخوانی سال {year} انجام نشد: {part.message}")
    _import(view, jalali.year_bounds(current)[0], last, batch=batch, confirm_delete=batch.confirm_delete)


def execute(batch):
    """Run a Rahkaran batch; problems end up in its status and message."""
    batch.status = "running"
    batch.started_at = timezone.now()
    batch.save()
    settings = SiteSettings.load()
    last = _last_day(settings)
    try:
        with rahkaran.open_view() as view:
            if batch.job == "full":
                _import_years(view, batch, settings, last)
            else:
                first = timezone.localdate() - datetime.timedelta(days=settings.reload_window_days)
                _import(view, first, last, batch=batch, confirm_delete=batch.confirm_delete)
            if batch.job != "window" and batch.status in LOADED:
                _reconcile_into(batch, view, settings, last)
    except ContractError as exc:
        _fail(batch, str(exc))
    except Exception as exc:
        log.exception("Rahkaran job failed")
        _fail(batch, f"خطای پیش‌بینی‌نشده: {type(exc).__name__}")
    heartbeat()
    return batch


def _fail(batch, message):
    batch.status = "failed"
    batch.message = message
    batch.finished_at = timezone.now()
    batch.save()
    DataQualityIssue.objects.create(batch=batch, severity="error", code="rahkaran", message=message)


def run_now(job, *, user=None, confirm_delete=False):
    """Run a job in this process (command line)."""
    with sync_lock() as held:
        if not held:
            raise NotNow("به‌روزرسانی دیگری در حال اجراست.")
        _close_interrupted()
        return execute(_new_batch(job, user, confirm_delete, "running"))


# --- Comparing totals ------------------------------------------------------

def stored_months():
    lines = SalesLine.objects.order_by().values_list("jyear", "jmonth").annotate(
        rows=Count("id"), qty_sum=Sum(Cast("qty", FloatField())), net_sum=Sum("net"), ex_tax_sum=Sum("net_ex_tax"),
        cost_rows=Count("id", filter=Q(unit_cost__isnull=False) & ~Q(unit_cost=0)),
    )
    return {(row[0], row[1]): Totals(row[2], float(row[3]), float(row[4]), float(row[5]), row[6]) for row in lines}


def same(source, stored):
    """Equal, allowing for the rounding of each stored line."""
    def close(a, b, per_row):
        return abs(a - b) <= per_row * source.rows + 1e-9 * abs(a) + 1e-6

    return (source.rows == stored.rows and source.cost_rows == stored.cost_rows
            and close(source.qty, stored.qty, 0.00005)
            and close(source.net, stored.net, 0.5) and close(source.net_ex_tax, stored.net_ex_tax, 0.5))


def _values(source, stored):
    names = ("rows", "qty", "net", "net_ex_tax", "cost_rows")
    return {f"{side}_{name}": getattr(totals, name)
            for side, totals in (("source", source), ("stored", stored)) for name in names}


def reconcile(view, settings, last):
    """Compare every month, re-read those that differ and record the result.

    Returns (months that still differ, months re-read, rows outside the valid dates).
    """
    def compare():
        months, outside = rahkaran.by_month(view.daily_totals(), settings.earliest_year, last)
        stored = stored_months()
        pairs = {key: (months.get(key, Totals()), stored.get(key, Totals())) for key in months.keys() | stored.keys()}
        return pairs, outside

    heartbeat()
    pairs, outside = compare()
    known = {(check.jyear, check.jmonth): check for check in MonthCheck.objects.exclude(status="ok")}
    repairs = {}
    for key in sorted((key for key, pair in pairs.items() if not same(*pair)), reverse=True):
        source, stored = pairs[key]
        check = known.get(key)
        unchanged = check is not None and all(getattr(check, k) == v for k, v in _values(source, stored).items())
        # A month missing in Rahkaran may come from an older Excel file, and
        # reading a month again that did not change gives the same result.
        if source.rows and not unchanged and len(repairs) < MAX_REPAIRS:
            first, end = jalali.month_bounds(*key)
            repairs[key] = _import(view, first, min(end, last), job="repair")
    if repairs:
        pairs, outside = compare()

    now, checks = timezone.now(), []
    for (year, month), (source, stored) in pairs.items():
        repair, before = repairs.get((year, month)), known.get((year, month))
        if same(source, stored):
            status = "ok"
        elif not source.rows:
            status = "not_in_source"
        elif repair is not None:
            explained = repair.status in LOADED and (repair.rows_read, repair.rows_loaded) == (source.rows, stored.rows)
            status = "rejected" if explained else "differs"
        else:
            status = before.status if before is not None and before.status == "rejected" else "differs"
        checks.append(MonthCheck(jyear=year, jmonth=month, status=status, checked_at=now, **_values(source, stored)))
    with transaction.atomic():
        MonthCheck.objects.all().delete()
        MonthCheck.objects.bulk_create(checks)
    return [check for check in checks if check.status != "ok"], repairs, outside


def _reconcile_into(batch, view, settings, last):
    differing, repairs, outside = reconcile(view, settings, last)
    issues = []
    if repairs:
        issues.append(("info", "months_reread", "ماه‌هایی که با راهکاران نمی‌خواندند و از نو خوانده شدند",
                       [f"{y}/{m:02d}" for y, m in repairs]))
    if differing:
        issues.append(("warning", "reconciliation", "جمع این ماه‌ها هنوز با راهکاران برابر نیست",
                       [f"{check} ({check.get_status_display()})" for check in differing]))
    for severity, code, message, samples in issues:
        DataQualityIssue.objects.create(batch=batch, severity=severity, code=code, message=message,
                                        count=len(samples), samples=samples[:10])
    if outside:
        DataQualityIssue.objects.create(batch=batch, severity="warning", code="dates_outside", count=outside,
                                        message="ردیف‌هایی در راهکاران که تاریخشان خوانا نیست یا بیرون از بازه معتبر است")
    if (differing or outside) and batch.status == "success":
        batch.status = "warning"
    batch.finished_at = timezone.now()
    batch.save()


# --- Schedule --------------------------------------------------------------

def _own_batches():
    return ImportBatch.objects.filter(source="rahkaran", job__in=JOBS)


def first_load_done():
    """Nothing runs by itself before someone has loaded the whole history once."""
    return _own_batches().filter(job="full", status__in=LOADED).exists()


def _failures(batches):
    """How many of the newest batches failed in a row."""
    count = 0
    for status in batches.order_by("-started_at").values_list("status", flat=True)[:10]:
        if status != "failed":
            break
        count += 1
    return count


def _retry_after(failures, longest):
    return min(FIRST_RETRY * 2 ** (failures - 1), longest)


def nightly_slot(now, settings):
    """The latest moment the nightly job was scheduled for."""
    slot = now.replace(hour=min(settings.nightly_refresh_hour, 23), minute=0, second=0, microsecond=0)
    return slot if slot <= now else slot - datetime.timedelta(days=1)


def due(now, settings):
    """The job the schedule asks for at this moment, or None."""
    if not first_load_done():
        return None
    now = timezone.localtime(now)
    batches = _own_batches()
    latest = batches.order_by("-started_at").first()

    slot = nightly_slot(now, settings)
    tonight = batches.filter(job__in=("nightly", "full"), started_at__gte=slot)
    if not tonight.filter(status__in=LOADED).exists():
        failures = _failures(tonight)
        if failures == 0 or (failures < NIGHTLY_ATTEMPTS
                             and now - latest.started_at >= _retry_after(failures, NIGHT_LENGTH)):
            every = settings.full_reload_every_days
            last_full = batches.filter(job="full", status__in=LOADED).order_by("-started_at").first()
            # Half a day of slack, so that "7 days" is the 7th night and not the 8th.
            full_due = every and now - last_full.started_at >= datetime.timedelta(days=every, hours=-12)
            return "full" if full_due and now - slot < NIGHT_LENGTH else "nightly"

    every = datetime.timedelta(hours=settings.refresh_every_hours)
    if every and settings.refresh_work_hours_start <= now.hour < settings.refresh_work_hours_end:
        failures = _failures(batches)
        wait = _retry_after(failures, every) if failures else every
        if now - latest.started_at >= wait:
            return "window"
    return None


def heartbeat():
    SchedulerState.objects.update_or_create(pk=1, defaults={"seen_at": timezone.now()})


def _close_interrupted():
    """Holding the lock means no job is running, so one that says so was cut off."""
    for batch in ImportBatch.objects.filter(source="rahkaran", status="running"):
        _fail(batch, "کار پیش از پایان قطع شد (مثلاً با خاموش شدن سرور). ورود نیمه‌کاره‌ای در داده نمانده است.")


def tick(now=None):
    """One round of the scheduler; returns the batch it ran, if any."""
    heartbeat()
    if not rahkaran.configured():
        return None
    with sync_lock() as held:
        if not held:
            return None
        _close_interrupted()
        batch = _own_batches().filter(status="pending").order_by("started_at").first()
        if batch is None:
            job = due(now or timezone.now(), SiteSettings.load())
            if job is None:
                return None
            batch = _new_batch(job, None, False, "running")
        return execute(batch)


# --- Requests from people --------------------------------------------------

def _new_batch(job, user, confirm_delete, status):
    return ImportBatch.objects.create(source="rahkaran", mode="replace_range", job=job, created_by=user,
                                      confirm_delete=confirm_delete, status=status)


def active():
    return _own_batches().filter(status__in=["pending", "running"]).order_by("started_at").first()


def worker_alive(now=None):
    seen, now = SchedulerState.load().seen_at, now or timezone.now()
    if seen is None:
        return False
    busy = _own_batches().filter(status="running").exists()
    return now - seen < (LONGEST_STEP if busy else SEEN_RECENTLY)


def next_manual_refresh(now=None):
    """When a manual refresh is allowed again, or None if it is now."""
    latest = _own_batches().order_by("-started_at").first()
    if latest is None:
        return None
    allowed = latest.started_at + datetime.timedelta(minutes=SiteSettings.load().manual_refresh_min_minutes)
    return allowed if allowed > (now or timezone.now()) else None


def why_not(now=None):
    """Why a manual refresh is not possible at this moment, or ""."""
    if not rahkaran.configured():
        return "اتصال به راهکاران هنوز تنظیم نشده است."
    if not worker_alive(now):
        return "سرویس به‌روزرسانی روشن نیست. به مدیر سامانه خبر دهید."
    if not first_load_done():
        return "بارگذاری اولیه از راهکاران هنوز انجام نشده است."
    if active():
        return "به‌روزرسانی در حال انجام است."
    allowed = next_manual_refresh(now)
    if allowed:
        return f"به‌روزرسانی تازه اجرا شده است. نوبت بعدی از ساعت {timezone.localtime(allowed):%H:%M} ممکن است."
    return ""


def request(job, *, user=None, confirm_delete=False, limited=True):
    """Queue a job. limited: apply the rules for ordinary users, not admins."""
    with transaction.atomic():
        SchedulerState.objects.get_or_create(pk=1)
        SchedulerState.objects.select_for_update().get(pk=1)  # one request at a time
        batch = active()
        if batch is not None:
            return batch
        reason = why_not() if limited else ""
        if reason:
            raise NotNow(reason)
        return _new_batch(job, user, confirm_delete, "pending")
