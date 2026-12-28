"""The Rahkaran connection, played by a SQLite file with the view's columns."""

import datetime
import io
import sqlite3
import tempfile
from contextlib import closing
from pathlib import Path
from unittest import mock

from django.conf import settings
from django.contrib.auth.models import User
from django.core.management import CommandError, call_command
from django.test import SimpleTestCase, TestCase, override_settings
from django.utils import timezone

from core import jalali
from core.models import AccessScope, SiteSettings
from warehouse.models import SalesLine

from . import rahkaran, sync
from .models import ImportBatch, MonthCheck, SchedulerState
from .pipeline import run_import
from .sources import DataFrameSource
from .testing import frame, line, refund


def ago(days):
    """The Jalali date `days` days ago, as the view writes it."""
    return (jalali.today() - datetime.timedelta(days=days)).strftime("%Y/%m/%d")


def ids():
    return set(SalesLine.objects.values_list("line_id", flat=True))


def codes(batch):
    return {issue.code: issue for issue in batch.issues.all()}


class RahkaranTestCase(TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "erp"
        config = {**settings.RAHKARAN, "engine": "sqlite", "database": str(self.path), "view": "sales"}
        override = override_settings(RAHKARAN=config)
        override.enable()
        self.addCleanup(override.disable)

    def erp(self, *lines, table="sales"):
        """Replace what Rahkaran holds."""
        with closing(sqlite3.connect(self.path)) as connection:
            frame(*lines).to_sql(table, connection, index=False, if_exists="replace")

    def loaded(self, *lines):
        """Rahkaran holds these lines and the first full load is done."""
        self.erp(*lines)
        batch = sync.run_now("full")
        self.assertIn(batch.status, sync.LOADED, batch.message)
        return batch


class ReadTests(RahkaranTestCase):
    def test_reads_only_the_asked_days(self):
        self.erp(line(line_id="before", date="1404/05/09"), line(line_id="first", date="1404/05/10"),
                 line(line_id="last", date="1404/05/12"), line(line_id="after", date="1404/05/13"))
        with rahkaran.open_view() as view:
            data = view.read(jalali.parse("1404/05/10").togregorian(), jalali.parse("1404/05/12").togregorian())
        self.assertEqual(set(data["UniqueID"]), {"first", "last"})

    def test_uses_the_separator_of_the_view(self):
        self.erp(line(line_id="A", date="1404-05-10"), line(line_id="B", date="1404-06-10"))
        with rahkaran.open_view() as view:
            data = view.read(*jalali.month_bounds(1404, 5))
        self.assertEqual(list(data["UniqueID"]), ["A"])

    def test_dates_in_another_form_are_refused(self):
        for value in ("1404/5/1", "14040501", "2025/08/01"):
            self.erp(line(date=value))
            with rahkaran.open_view() as view, self.assertRaisesMessage(rahkaran.RahkaranError, "1405/08/25"):
                view.read(*jalali.month_bounds(1404, 5))

    def test_column_names_with_arabic_letters_are_found(self):
        data = frame(line(line_id="A", date="1404/05/10")).rename(columns={"کد کالا": "كد كالا", "شهر": "شهر "})
        with closing(sqlite3.connect(self.path)) as connection:
            data.to_sql("sales", connection, index=False)
        with rahkaran.open_view() as view:
            self.assertEqual(view.columns()["product_code"], "كد كالا")
            self.assertEqual(list(view.read(*jalali.month_bounds(1404, 5))["کد کالا"]), ["P1"])

    def test_missing_column_and_missing_view_fail_with_a_clear_message(self):
        data = frame(line()).drop(columns=["خالص بدون مالیات"])
        with closing(sqlite3.connect(self.path)) as connection:
            data.to_sql("sales", connection, index=False)
        batch = sync.run_now("window")
        self.assertEqual(batch.status, "failed")
        self.assertIn("خالص بدون مالیات", batch.message)
        with override_settings(RAHKARAN={**settings.RAHKARAN, "view": "nowhere"}):
            batch = sync.run_now("window")
        self.assertEqual(batch.status, "failed")
        self.assertNotIn("nowhere", batch.message)


class ErrorTextTests(SimpleTestCase):
    def test_server_text_never_reaches_the_message(self):
        class DriverError(Exception):
            pass

        secret = b"Login failed for user 'someone' on 10.0.0.5"
        for args, expected in [(((18456, secret),), "رمز"), ((18456, secret), "رمز"), ((99999, secret), "کد 99999"),
                               ((secret,), "خطای پایگاه داده")]:
            with self.assertLogs("ingest.rahkaran"), self.assertRaises(rahkaran.RahkaranError) as caught:
                with rahkaran._explained(DriverError):
                    raise DriverError(*args)
            self.assertIn(expected, str(caught.exception))
            self.assertNotIn("someone", str(caught.exception))

    def test_view_name_is_quoted(self):
        self.assertEqual(rahkaran._quote_path("brain.Sales Lines"), "[brain].[Sales Lines]")
        self.assertEqual(rahkaran._quote_path("[brain].[Sales]"), "[brain].[Sales]")
        self.assertEqual(rahkaran._quote("a] DROP"), "[a]] DROP]")


class WindowTests(RahkaranTestCase):
    def test_edits_deletions_and_returns_of_recent_days_arrive(self):
        old = line(line_id="old", date="1400/01/05")
        recent = [line(line_id=f"R{n}", date=ago(3)) for n in range(30)]
        self.loaded(old, *recent)
        # R0 is deleted, R1 edited, a return is added.
        self.erp(old, line(line_id="R1", date=ago(3), qty=7), *recent[2:], refund(100, ago(1), line_id="back"))
        batch = sync.run_now("window")
        self.assertIn(batch.status, sync.LOADED)
        self.assertEqual(ids(), {"old", "back"} | {f"R{n}" for n in range(1, 30)})
        self.assertEqual(SalesLine.objects.get(line_id="R1").qty, 7)

    def test_whole_window_counts_even_where_nothing_was_sold(self):
        """A deleted invoice on the window's last day is noticed although no row has that date."""
        rows = [line(line_id=f"R{n}", date=ago(20)) for n in range(30)]
        self.loaded(*rows, line(line_id="today", date=ago(0)))
        self.erp(*rows)
        sync.run_now("window")
        self.assertNotIn("today", ids())

    def test_a_view_that_lost_its_rows_deletes_nothing(self):
        rows = [line(line_id=f"R{n}", date=ago(3)) for n in range(10)]
        self.loaded(*rows)
        self.erp(line(line_id="old", date="1400/01/05"))
        batch = sync.run_now("window")
        self.assertEqual(batch.status, "failed")
        self.assertIn("راهکاران", batch.message)
        self.assertEqual(len(ids()), 10)
        batch = sync.run_now("window", confirm_delete=True)
        self.assertIn(batch.status, sync.LOADED)
        self.assertEqual(ids(), set())

    def test_a_quiet_window_is_not_an_error(self):
        self.loaded(line(line_id="old", date="1400/01/05"))
        batch = sync.run_now("window")
        self.assertEqual((batch.status, batch.rows_read), ("success", 0))

    def test_a_row_that_became_unreadable_keeps_its_last_good_version(self):
        rows = [line(line_id=f"R{n}", date=ago(3)) for n in range(30)]
        self.loaded(*rows)
        self.erp(*rows[1:-1], line(line_id="R29", date=ago(3), net_ex_tax="نامشخص"))
        batch = sync.run_now("window")  # R0 deleted; R29 rejected, which must not block the import
        self.assertIn(batch.status, sync.LOADED)
        self.assertEqual(batch.rows_rejected, 1)
        self.assertEqual(ids(), {f"R{n}" for n in range(1, 30)})

    def test_a_line_that_is_no_longer_a_sale_is_removed(self):
        rows = [line(line_id=f"R{n}", date=ago(3)) for n in range(30)]
        self.loaded(*rows)
        self.erp(*rows[1:], line(line_id="R0", date=ago(3), doc_type="پیش‌فاکتور"))
        sync.run_now("window")
        self.assertEqual(ids(), {f"R{n}" for n in range(1, 30)})


class FullLoadTests(RahkaranTestCase):
    def test_reads_every_year_and_compares(self):
        batch = self.loaded(line(line_id="A", date="1399/12/30"), line(line_id="B", date="1401/01/01"),
                            line(line_id="C", date=ago(0)))
        self.assertEqual(ids(), {"A", "B", "C"})
        self.assertEqual(set(MonthCheck.objects.values_list("status", flat=True)), {"ok"})
        self.assertEqual(ImportBatch.objects.filter(job="year").count(), jalali.today().year - 1399)
        self.assertEqual(batch.job, "full")

    def test_a_failed_year_stops_the_load(self):
        run_import(DataFrameSource(frame(*[line(line_id=f"excel-{n}", date="1400/02/01") for n in range(5)])))
        self.erp(line(line_id="A", date="1399/05/01"), line(line_id="B", date="1400/02/01"), line(line_id="C", date=ago(0)))
        batch = sync.run_now("full")
        self.assertEqual(batch.status, "failed")
        self.assertIn("1400", batch.message)
        self.assertFalse(sync.first_load_done())
        batch = sync.run_now("full", confirm_delete=True)
        self.assertIn(batch.status, sync.LOADED)
        self.assertEqual(ids(), {"A", "B", "C"})


class ReconciliationTests(RahkaranTestCase):
    def setUp(self):
        super().setUp()
        self.rows = [line(line_id=f"M{month}-{n}", date=f"1402/{month:02d}/05") for month in (1, 2, 3) for n in range(30)]
        self.loaded(*self.rows)

    def check(self, month):
        return MonthCheck.objects.get(jyear=1402, jmonth=month)

    def repairs(self):
        return ImportBatch.objects.filter(job="repair").count()

    def test_late_cost_and_old_edits_are_picked_up(self):
        rows = [dict(row) for row in self.rows]
        rows[0]["unit_cost"] = -50  # month 1: cost entered later
        rows[30]["net_ex_tax"] = 850  # month 2: amount edited
        del rows[60]  # month 3: line deleted
        self.erp(*rows)
        batch = sync.run_now("nightly")
        self.assertEqual(self.repairs(), 3)
        self.assertEqual(SalesLine.objects.get(line_id="M1-0").unit_cost, -50)
        self.assertEqual(SalesLine.objects.get(line_id="M2-0").net_ex_tax, 850)
        self.assertNotIn("M3-0", ids())
        self.assertFalse(MonthCheck.objects.exclude(status="ok").exists())
        self.assertEqual(codes(batch)["months_reread"].count, 3)
        self.assertNotIn("reconciliation", codes(batch))

    def test_a_window_refresh_does_not_compare(self):
        self.erp(*self.rows[1:])
        sync.run_now("window")
        self.assertEqual(self.repairs(), 0)

    def test_rows_no_import_accepts_are_explained_and_not_read_every_night(self):
        self.erp(*self.rows, line(line_id="odd", date="1402/01/09", doc_type="حواله"))
        batch = sync.run_now("nightly")
        self.assertEqual(self.check(1).status, "rejected")
        self.assertEqual((self.check(1).source_rows, self.check(1).stored_rows), (31, 30))
        self.assertEqual(batch.status, "warning")
        self.assertIn("reconciliation", codes(batch))
        self.assertEqual(self.repairs(), 1)
        sync.run_now("nightly")
        self.assertEqual(self.repairs(), 1)
        self.assertEqual(self.check(1).status, "rejected")

    def test_a_month_missing_in_rahkaran_is_reported_and_kept(self):
        self.erp(*self.rows[30:])
        sync.run_now("nightly")
        self.assertEqual(self.check(1).status, "not_in_source")
        self.assertIn("M1-0", ids())

    def test_a_suspicious_month_is_reported_and_kept(self):
        self.erp(*self.rows[20:])  # two thirds of month 1 are gone
        sync.run_now("nightly")
        self.assertEqual(self.check(1).status, "differs")
        self.assertIn("M1-0", ids())

    def test_rows_with_impossible_dates_are_counted(self):
        self.erp(*self.rows, line(date="1450/01/01"), line(date=None))
        batch = sync.run_now("nightly")
        self.assertEqual(codes(batch)["dates_outside"].count, 2)

    def test_rounding_of_stored_lines_is_not_a_difference(self):
        a = rahkaran.Totals(1000, 10.00004, 5_000_000_000_400.4, 900.0, 3)
        b = rahkaran.Totals(1000, 10.0, 5_000_000_000_000.0, 900.0, 3)
        self.assertTrue(sync.same(a, b))
        self.assertFalse(sync.same(a, rahkaran.Totals(1000, 10.0, 5_000_000_100_000.0, 900.0, 3)))
        self.assertFalse(sync.same(a, rahkaran.Totals(999, 10.0, 5_000_000_000_000.0, 900.0, 3)))


class ScheduleTests(TestCase):
    """When the schedule asks for what; nothing is read here."""

    def setUp(self):
        self.settings = SiteSettings.load()  # every 2 hours from 8 to 18, nightly at 2, full every 7 days

    def at(self, day, hour, minute=0):
        return timezone.make_aware(datetime.datetime(2026, 6, day, hour, minute))

    def ran(self, job, moment, status="success"):
        batch = ImportBatch.objects.create(source="rahkaran", job=job, status=status)
        ImportBatch.objects.filter(pk=batch.pk).update(started_at=moment)

    def due(self, day, hour, minute=0):
        return sync.due(self.at(day, hour, minute), self.settings)

    def test_nothing_runs_before_the_first_full_load(self):
        self.assertIsNone(self.due(10, 10))
        self.ran("full", self.at(9, 12), status="failed")
        self.assertIsNone(self.due(10, 10))

    def test_working_hours(self):
        self.ran("full", self.at(9, 12))
        self.ran("nightly", self.at(10, 2))
        self.assertIsNone(self.due(10, 7, 59))
        self.assertEqual(self.due(10, 8), "window")
        self.ran("window", self.at(10, 8))
        self.assertIsNone(self.due(10, 9, 59))
        self.assertEqual(self.due(10, 10), "window")
        self.assertIsNone(self.due(10, 18))

    def test_zero_hours_means_only_at_night(self):
        self.ran("full", self.at(9, 12))
        self.ran("nightly", self.at(10, 2))
        self.settings.refresh_every_hours = 0
        self.assertIsNone(self.due(10, 12))
        self.assertEqual(self.due(11, 2), "nightly")

    def test_nightly_runs_once_and_catches_up(self):
        self.ran("full", self.at(9, 12))
        self.assertEqual(self.due(10, 2), "nightly")
        self.assertEqual(self.due(10, 11), "nightly")  # the server was off at night
        self.ran("nightly", self.at(10, 11))
        self.assertIsNone(self.due(10, 11, 30))

    def test_full_reload_every_week_and_only_at_night(self):
        self.ran("full", self.at(9, 2))
        self.assertEqual(self.due(15, 2), "nightly")
        self.assertEqual(self.due(16, 2), "full")
        self.assertEqual(self.due(16, 9), "nightly")
        self.settings.full_reload_every_days = 0
        self.assertEqual(self.due(16, 2), "nightly")

    def test_failures_are_retried_with_growing_pauses(self):
        self.ran("full", self.at(9, 12))
        self.ran("nightly", self.at(10, 2), status="failed")
        self.assertIsNone(self.due(10, 2, 10))
        self.assertEqual(self.due(10, 2, 15), "nightly")
        self.ran("nightly", self.at(10, 2, 15), status="failed")
        self.assertIsNone(self.due(10, 2, 40))
        self.assertEqual(self.due(10, 2, 45), "nightly")
        self.ran("nightly", self.at(10, 2, 45), status="failed")
        self.ran("nightly", self.at(10, 3, 45), status="failed")
        self.assertIsNone(self.due(10, 7))  # gives up until the next night
        self.assertEqual(self.due(10, 8), "window")
        self.assertEqual(self.due(11, 2), "nightly")


class SchedulerTests(RahkaranTestCase):
    def test_runs_queued_requests(self):
        self.loaded(line(line_id="A", date=ago(3)))
        self.erp(line(line_id="A", date=ago(3)), line(line_id="B", date=ago(2)))
        batch = sync.request("window", limited=False)
        self.assertEqual(batch.status, "pending")
        done = sync.tick()
        self.assertEqual(done.pk, batch.pk)
        self.assertIn(done.status, sync.LOADED)
        self.assertEqual(ids(), {"A", "B"})

    def test_a_job_that_was_cut_off_is_closed(self):
        batch = ImportBatch.objects.create(source="rahkaran", job="window", status="running")
        excel = ImportBatch.objects.create(source="excel", status="running")
        sync.tick()
        batch.refresh_from_db()
        excel.refresh_from_db()
        self.assertEqual((batch.status, excel.status), ("failed", "running"))

    def test_waits_while_another_process_works(self):
        with mock.patch("ingest.sync.sync_lock") as lock:
            lock.return_value.__enter__.return_value = False
            sync.request("window", limited=False)
            self.assertIsNone(sync.tick())
            with self.assertRaises(sync.NotNow):
                sync.run_now("window")

    def test_unexpected_errors_are_recorded(self):
        with mock.patch("ingest.sync.rahkaran.open_view", side_effect=ValueError("secret")), self.assertLogs("ingest.sync"):
            batch = sync.run_now("window")
        self.assertEqual(batch.status, "failed")
        self.assertNotIn("secret", batch.message)


class RefreshApiTests(RahkaranTestCase):
    url = "/api/sync/"

    def setUp(self):
        super().setUp()
        self.admin = User.objects.create_superuser("boss", password="x")
        self.branch = User.objects.create_user("branch", password="x")
        AccessScope.objects.create(user=self.branch, org="تهران")
        self.client.force_login(self.admin)

    def alive(self):
        SchedulerState.objects.update_or_create(pk=1, defaults={"seen_at": timezone.now()})

    def age_batches(self, minutes=60):
        ImportBatch.objects.update(started_at=timezone.now() - datetime.timedelta(minutes=minutes))

    def test_needs_login(self):
        self.client.logout()
        self.assertEqual(self.client.get(self.url).status_code, 403)
        self.assertEqual(self.client.post(self.url).status_code, 403)

    def test_refresh_is_queued_once(self):
        self.loaded(line(line_id="A", date=ago(3)))
        self.age_batches()
        self.assertTrue(self.client.get(self.url).json()["can_refresh"])
        response = self.client.post(self.url)
        self.assertEqual(response.status_code, 202)
        self.assertEqual(response.json()["running"]["status"], "pending")
        self.assertFalse(response.json()["can_refresh"])
        self.assertEqual(self.client.post(self.url).status_code, 202)
        batch = ImportBatch.objects.get(status="pending")
        self.assertEqual((batch.job, batch.created_by), ("window", self.admin))
        sync.tick()
        state = self.client.get(self.url).json()
        self.assertIsNone(state["running"])
        self.assertIsNotNone(state["last_success"])

    def test_reasons_for_refusing(self):
        self.assertIn("روشن نیست", self.client.post(self.url).json()["detail"])
        self.alive()
        self.assertIn("بارگذاری اولیه", self.client.post(self.url).json()["detail"])
        self.loaded(line(line_id="A", date=ago(3)))
        response = self.client.post(self.url)
        self.assertEqual(response.status_code, 409)
        self.assertIn("تازه اجرا شده", response.json()["detail"])
        self.assertIsNotNone(self.client.get(self.url).json()["next_allowed_at"])
        with override_settings(RAHKARAN={**settings.RAHKARAN, "view": ""}):
            self.assertFalse(self.client.get(self.url).json()["configured"])
            self.assertEqual(self.client.post(self.url).status_code, 409)

    def test_branch_users_do_not_see_company_totals_or_messages(self):
        rows = [line(line_id=f"R{n}", date=ago(3), org="اصفهان") for n in range(10)]
        self.loaded(*rows)
        self.erp(line(line_id="old", date="1400/01/05"))
        sync.run_now("nightly")
        state = self.client.get(self.url).json()
        self.assertIn("اصفهان", state["last_error"])
        self.assertIsNotNone(state["reconciliation"])
        self.client.force_login(self.branch)
        state = self.client.get(self.url).json()
        self.assertNotIn("اصفهان", state["last_error"])
        self.assertIsNone(state["reconciliation"])

    def test_differing_months_are_listed(self):
        self.loaded(line(line_id="A", date="1402/01/05"), line(line_id="B", date="1402/02/05"))
        self.erp(line(line_id="A", date="1402/01/05"))
        sync.run_now("nightly")
        state = self.client.get(self.url).json()["reconciliation"]
        self.assertEqual(state["differing"], [{"year": 1402, "month": 2, "status": "not_in_source",
                                               "status_label": "در راهکاران نیست", "rows_diff": 1, "net_ex_tax_diff": 900}])

    def test_data_quality_page_shows_the_last_whole_refresh(self):
        self.loaded(line(line_id="A", date=ago(3)), line(line_id="B", date="1402/01/05"))
        self.erp(line(line_id="A", date=ago(3)), line(line_id="B", date="1402/01/05", net_ex_tax=500))
        nightly = sync.run_now("nightly")
        self.assertTrue(ImportBatch.objects.filter(job="repair", pk__gt=nightly.pk).exists())
        sync.request("window", limited=False)
        self.assertEqual(self.client.get("/api/data-quality/").json()["batch"]["id"], nightly.pk)

    @override_settings(STORAGES={**settings.STORAGES, "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"}})
    def test_admin_page_queues_any_job(self):
        self.assertContains(self.client.get("/admin/ingest/importbatch/"), "/admin/ingest/importbatch/rahkaran/")
        page = "/admin/ingest/importbatch/rahkaran/"
        self.assertContains(self.client.get(page), "سرویس به‌روزرسانی روشن نیست")
        self.client.post(page, {"job": "full", "confirm_delete": "on"})
        batch = ImportBatch.objects.get()
        self.assertEqual((batch.job, batch.confirm_delete, batch.status), ("full", True, "pending"))
        self.client.post(page, {"job": "window"})
        self.assertEqual(ImportBatch.objects.count(), 1)
        self.client.force_login(self.branch)
        self.assertEqual(self.client.get(page).status_code, 302)


class CommandTests(RahkaranTestCase):
    def check(self):
        out = io.StringIO()
        call_command("check_rahkaran", stdout=out)
        return out.getvalue()

    def test_check_reports_problems_without_loading(self):
        self.erp(line(line_id="A", date=ago(3)), line(line_id="A", date=ago(3)), line(doc_type="حواله", date=ago(3)))
        text = self.check()
        self.assertIn("UniqueID باید", text)
        self.assertIn("نوع سندی غیر از", text)
        self.assertNotIn("مشتری نمونه", text)
        self.assertFalse(SalesLine.objects.exists())

    def test_check_finds_dates_a_range_would_miss(self):
        self.erp(line(date="1404/05/10"), line(date="1404/5/9"))
        self.assertIn("شکل تاریخ", self.check())

    def test_failures_end_the_command_with_an_error(self):
        self.erp(line(date="بی‌تاریخ"))
        for command, options in (("check_rahkaran", {}), ("sync_rahkaran", {"job": "full"})):
            with self.assertRaises(CommandError):
                call_command(command, stdout=io.StringIO(), **options)
