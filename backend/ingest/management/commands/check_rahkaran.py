"""Check the Rahkaran connection and view without loading anything.

The output holds no names, amounts, server address or login, so it can be
sent to whoever helps with the setup.
"""

import datetime
import time

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from core import jalali
from core.models import SiteSettings
from core.normalize import normalize_text
from ingest import rahkaran
from ingest.contract import BY_SOURCE, RETURN_DOC_TYPES, SALE_DOC_TYPES, ContractError


class Command(BaseCommand):
    help = "Check the Rahkaran connection, the view's columns, dates and speed. Loads nothing."

    def handle(self, **options):
        try:
            with rahkaran.open_view() as view:
                self._check(view)
        except ContractError as exc:
            raise CommandError(str(exc))

    def _say(self, label, value):
        self.stdout.write(f"- {label}: {value}")

    def _check(self, view):
        problems = []
        self._say("اتصال", "برقرار شد")
        if settings.RAHKARAN["engine"] == "mssql":
            version, edition, row_versions = view.server_facts()
            self._say("نسخه SQL Server", f"{version}، {edition}")
            self._say("Read Committed Snapshot", {1: "روشن", 0: "خاموش"}.get(row_versions, "نامشخص"))

        headers = {normalize_text(h) for h in view.headers()}
        optional = [c.source for c in BY_SOURCE.values() if not c.required and normalize_text(c.source) not in headers]
        self._say("ستون‌های view", len(headers))
        self._say("ستون‌های اختیاری که نیستند", "، ".join(optional) or "—")
        view.columns()  # stops here when a required column is missing
        self._say("ستون‌های لازم", "همه هستند")

        site, today = SiteSettings.load(), timezone.localdate()
        started = time.monotonic()
        daily = view.daily_totals()
        self._say("زمان جمع زدن کل تاریخچه", f"{time.monotonic() - started:.1f} ثانیه")
        months, outside = rahkaran.by_month(daily, site.earliest_year,
                                            today + datetime.timedelta(days=site.future_days_allowed))
        if not months:
            raise ContractError("view فروش هیچ ردیفی با تاریخ معتبر ندارد.")
        self._say("تعداد ردیف", f"{sum(t.rows for _, t in daily):,}")
        self._say("بازه", " تا ".join(f"{y}/{m:02d}" for y, m in (min(months), max(months))))
        gaps = [f"{y}/{m:02d}" for y in range(min(months)[0], max(months)[0] + 1) for m in range(1, 13)
                if min(months) < (y, m) < max(months) and (y, m) not in months]
        self._say("ماه‌های بی‌ردیف", "، ".join(gaps[:24]) or "—")
        if outside:
            problems.append(f"{outside:,} ردیف تاریخ ناخوانا یا بیرون از بازه معتبر دارد.")

        repeated = view.duplicate_ids()
        self._say("شناسه‌های تکراری", f"{repeated:,}")
        if repeated:
            problems.append("UniqueID باید برای هر قلم یکتا باشد؛ شاید یکی از joinهای view ردیف را تکرار می‌کند.")
        types = {normalize_text(value) or "(خالی)": count for value, count in view.counts("doc_type")}
        self._say("نوع‌های سند", "، ".join(f"{name}: {count:,}" for name, count in types.items()))
        if set(types) - SALE_DOC_TYPES - RETURN_DOC_TYPES:
            problems.append("نوع سندی غیر از «فاکتور» و «فاکتور برگشتی» هست؛ این ردیف‌ها وارد نمی‌شوند.")

        started = time.monotonic()
        frame = view.read(today - datetime.timedelta(days=site.reload_window_days), today)
        self._say(f"خواندن {site.reload_window_days} روز اخیر", f"{len(frame):,} ردیف در {time.monotonic() - started:.1f} ثانیه")
        year, month = max(months)
        first, last = jalali.month_bounds(year, month)
        if len(view.read(first, last)) < months[(year, month)].rows:
            problems.append("شکل تاریخ در همه ردیف‌ها یکسان نیست؛ خواندن بازه‌ای بخشی از ردیف‌ها را جا می‌اندازد.")

        for problem in problems:
            self.stdout.write(f"! {problem}")
        self.stdout.write("بررسی تمام شد: " + (f"{len(problems)} مورد باید اصلاح شود." if problems else "همه چیز آماده است."))
