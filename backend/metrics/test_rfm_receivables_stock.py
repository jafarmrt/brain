"""RFM segments, what customers owe, and stock that does not sell."""

import datetime
import io
from unittest import mock

import pandas as pd
from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase, override_settings

from core import jalali
from core.models import AccessScope, SiteSettings, UserAccess, ValueAlias
from core.test_access import PLAIN_STATIC
from ingest.pipeline import run_import
from ingest.snapshots import SnapshotError, import_snapshot
from ingest.sources import DataFrameSource
from ingest.testing import frame, refund, sale
from warehouse import recompute
from warehouse.models import Receivable, StockItem

from . import definitions, receivables, rfm, stock


def day(text):
    return jalali.parse(text).togregorian()


def load(*lines):
    run_import(DataFrameSource(frame(*lines)))


def excel(rows):
    out = io.BytesIO()
    pd.DataFrame(rows).to_excel(out, index=False)
    out.seek(0)
    return out


def person(name, *, orgs=(), **options):
    user = User.objects.create_user(name, password="x")
    UserAccess.objects.create(user=user, **options)
    for org in orgs:
        AccessScope.objects.create(user=user, org=org)
    return user


class RfmTests(TestCase):
    def test_every_score_has_exactly_one_segment(self):
        scores = [s for segment in definitions.RFM_SEGMENTS for s in segment.scores]
        every = {f"{r}{f}{m}" for r in range(1, 6) for f in range(1, 6) for m in range(1, 6)}
        self.assertEqual(len(scores), 125)
        self.assertEqual(set(scores), every)

    def test_fifths_and_ties(self):
        scores, limits = rfm.score({c: c for c in range(1, 11)})
        self.assertEqual([scores[c] for c in range(1, 11)], [1, 1, 2, 2, 3, 3, 4, 4, 5, 5])
        self.assertEqual(len(limits), 4)
        tied, _ = rfm.score({"a": 1, "b": 1, "c": 1, "d": 9, "none": None})
        self.assertEqual({tied["a"], tied["b"], tied["c"], tied["none"]}, {1})
        self.assertEqual(tied["d"], 5)
        self.assertEqual(rfm.score({}), ({}, []))

    def setUp(self):
        # C1 bought long ago and little, C5 yesterday, often and a lot.
        lines = []
        for i, month in enumerate(["1403/06/01", "1404/01/10", "1404/07/10", "1404/12/10", "1405/05/01"], start=1):
            for n in range(i):
                lines.append(sale(1000 * i, month, customer_code=f"C{i}", customer_name=f"مشتری {i}", agent=f"واسط {i % 2}",
                                  channel="پروژه" if i > 2 else "شوروم", invoice_no=f"F{i}-{n}", qty=1000, qty2=1000))
        load(*lines)

    def by_code(self, params=None, **options):
        return {r["code"]: r for r in rfm.overview(None, params or {}, **options)["rows"]}

    def test_standard_scores_count_invoices_and_total_purchases(self):
        rows = self.by_code()
        self.assertEqual({c: r["score"] for c, r in rows.items()}, {f"C{i}": str(i) * 3 for i in range(1, 6)})
        self.assertEqual(rows["C5"]["segment"], "champion")
        self.assertEqual((rows["C5"]["frequency"], rows["C5"]["monetary"]), (5, 25000))

    def test_filters_pick_customers_but_never_change_a_segment(self):
        self.assertEqual({c: r["score"] for c, r in self.by_code({"channel": "شوروم"}).items()}, {"C1": "111", "C2": "222"})
        self.assertEqual(set(self.by_code({"agent": "واسط 0"})), {"C2", "C4"})
        result = rfm.overview(None, {"channel": "شوروم"}, segment="lost")
        self.assertEqual((result["scored"], result["customers"], result["count"]), (5, 2, 1))
        self.assertAlmostEqual(sum(s["amount"] for s in result["segments"]), result["amount"])

    def test_purchases_before_the_window_do_not_count(self):
        load(sale(10**9, "1400/01/10", customer_code="OLD"))
        self.assertNotIn("OLD", self.by_code())

    def test_the_report_method_scores_the_average_price_of_a_unit(self):
        SiteSettings.load()
        SiteSettings.objects.update(rfm_method="report")
        # One small, expensive item: the lowest purchase, and yet the highest monetary score.
        load(sale(900, "1404/02/01", customer_code="DEAR", qty=1, qty2=1),
             refund(500, "1405/05/02", customer_code="C1", qty=-500))
        rows = self.by_code()
        self.assertEqual(rows["DEAR"]["score"][2], "5")
        self.assertEqual((rows["C1"]["frequency"], rows["C1"]["days_since"]), (2, 0))  # a return counts here

    def test_a_limited_person_is_scored_among_their_own_customers(self):
        load(sale(5, "1405/04/01", customer_code="X", org="اصفهان"))
        result = rfm.overview(person("m", orgs=["اصفهان"]), {})
        self.assertEqual([r["code"] for r in result["rows"]], ["X"])

    def test_an_unknown_segment_is_refused(self):
        with self.assertRaises(KeyError):
            rfm.overview(None, {}, segment="x")


class ReceivableTests(TestCase):
    AS_OF = "1405/05/10"

    def owe(self, **balances):
        Receivable.objects.bulk_create(
            Receivable(as_of=day(self.AS_OF), code=c, name=f"مشتری {c}", agent="واسط یک", balance=b) for c, b in balances.items())

    def test_what_is_owed_belongs_to_the_latest_invoices(self):
        d = [day(f"1405/0{m}/01") for m in range(1, 6)]
        parts = receivables.unpaid_invoices([(d[0], 100), (d[1], 50), (d[2], 30)], 60)
        self.assertEqual(parts, [(d[2], 30), (d[1], 30)])
        # A return takes its amount off the purchase just before it.
        parts = receivables.unpaid_invoices([(d[0], 100), (d[1], 50), (d[2], -60), (d[3], 20)], 60)
        self.assertEqual(parts, [(d[3], 20), (d[0], 40)])
        # More than all invoices together: the rest has no known age.
        self.assertEqual(receivables.unpaid_invoices([(d[0], 10)], 25), [(d[0], 10), (None, 15)])

    def test_totals_ages_and_sides(self):
        load(sale(100, "1405/05/01", customer_code="A"), sale(100, "1404/10/01", customer_code="A"),
             sale(70, "1405/05/02", customer_code="B"))
        self.owe(A=150, B=-40, C=10, Z=0)
        result = receivables.overview(None, {})
        self.assertEqual((result["owed"], result["credit"], result["net"]), (160, 40, 120))
        self.assertEqual((result["debtors"], result["creditors"]), (2, 1))
        ages = {a["name"]: a["amount"] for a in result["ages"]}
        self.assertEqual((ages["d30"], ages["d365"], ages["unknown"]), (100, 50, 10))
        self.assertEqual(sum(ages.values()), result["owed"])
        self.assertEqual(result["old_amount"], 60)
        first, second = result["rows"]
        self.assertEqual((first["code"], first["old_amount"], first["year_amount"], first["known"]), ("A", 50, 200, True))
        self.assertEqual((second["code"], second["unexplained"], second["oldest_days"], second["known"]), ("C", True, None, False))
        self.assertAlmostEqual(result["collection_days"], 365 * 160 / 270)
        self.assertEqual([r["code"] for r in receivables.overview(None, {}, side="credit")["rows"]], ["B"])

    def test_only_the_latest_day_is_shown_and_later_sales_are_ignored(self):
        load(sale(100, "1405/05/20", customer_code="A"))
        self.owe(A=50)
        Receivable.objects.create(as_of=day("1405/04/01"), code="A", name="ا", balance=999)
        result = receivables.overview(None, {})
        self.assertEqual((result["as_of"], result["owed"]), (self.AS_OF, 50))
        self.assertTrue(result["rows"][0]["unexplained"])

    def test_a_limited_person_sees_only_customers_that_are_wholly_theirs(self):
        load(sale(10, "1405/05/01", customer_code="MINE", org="اصفهان"), sale(10, "1405/05/01", customer_code="BOTH", org="اصفهان"),
             sale(10, "1405/05/01", customer_code="BOTH", org="تهران"), sale(10, "1405/05/01", customer_code="THEIRS", org="تهران"))
        self.owe(MINE=1, BOTH=2, THEIRS=4, NOBODY=8)
        result = receivables.overview(person("m", orgs=["اصفهان"]), {})
        self.assertEqual(([r["code"] for r in result["rows"]], result["owed"], result["limited"]), (["MINE"], 1, True))
        self.assertEqual(receivables.overview(person("nothing"), {})["rows"], [])

    def test_nothing_loaded(self):
        self.assertEqual(receivables.overview(None, {}), {"as_of": None})


class StockTests(TestCase):
    AS_OF = "1405/05/10"

    def put(self, code, *, sold=None, received=None, qty=1, value=100, level2="پارکت", **extra):
        as_of = day(self.AS_OF)
        ago = lambda days: None if days is None else as_of - datetime.timedelta(days=days)  # noqa: E731
        StockItem.objects.create(as_of=as_of, code=code, name=code, qty=qty, value=value, level2=level2,
                                 last_sale=ago(sold), last_in=ago(received), **extra)

    def test_status_follows_the_last_sale_and_the_last_arrival(self):
        self.put("moving", sold=90, received=900)
        self.put("arrived", sold=400, received=10)
        self.put("slow", sold=91, received=900)
        self.put("dead", sold=366, received=900, value=300)
        self.put("never", received=900)
        self.put("gone", sold=500, qty=0)
        result = stock.overview(None, {})
        self.assertEqual({r["code"]: r["status"] for r in result["rows"]},
                         {n: n for n in ("moving", "arrived", "slow", "dead", "never")})
        self.assertEqual((result["value"], result["empty"], result["whole"]), (700, 1, True))
        self.assertEqual((result["idle"]["count"], result["idle"]["value"]), (2, 400))
        self.assertEqual([r["code"] for r in stock.overview(None, {}, status="dead")["rows"]], ["dead"])

    def test_a_list_of_slow_stock_only_is_not_taken_for_the_whole_warehouse(self):
        self.put("slow", sold=100)
        self.assertFalse(stock.overview(None, {})["whole"])

    def test_groups_go_one_level_down(self):
        self.put("a", level3="برند یک", value=5)
        self.put("b", level3="برند دو", value=None)
        self.put("c", level2="موکت")
        self.assertEqual([(g["label"], g["value"]) for g in stock.overview(None, {})["groups"]], [("موکت", 100), ("پارکت", 5)])
        inside = stock.overview(None, {"level2": "پارکت"})
        self.assertEqual((inside["by"], [g["label"] for g in inside["groups"]]), ("level3", ["برند یک", "برند دو"]))
        self.assertEqual(inside["without_value"], 1)

    def test_only_for_people_who_see_everything(self):
        self.put("a")
        result = stock.overview(person("m", orgs=["تهران"], pages=["inventory"]), {})
        self.assertEqual(result, {"as_of": None, "limited": True})
        self.assertEqual(stock.overview(person("all", all_data=True), {})["products"], 1)


class SnapshotImportTests(TestCase):
    ROW = {"تفصيل طرف مقابل": "100", "عنوان طرف مقابل": "شركت نمونه", "مانده مطالبات": "(1,200)", "واسط فروش": "الف"}

    def test_names_are_normalised_and_the_same_day_is_replaced(self):
        ValueAlias.objects.create(field="agent", raw_value="الف", canonical_value="ب")
        import_snapshot("receivables", excel([self.ROW, {**self.ROW, "تفصيل طرف مقابل": 101}]), day("1405/05/01"))
        result = import_snapshot("receivables", excel([self.ROW]), day("1405/05/01"))
        self.assertEqual((result.loaded, result.replaced), (1, 2))
        row = Receivable.objects.get()
        self.assertEqual((row.code, row.name, row.balance, row.agent), ("100", "شرکت نمونه", -1200, "ب"))
        import_snapshot("receivables", excel([self.ROW]), day("1405/05/02"))
        self.assertEqual(Receivable.objects.count(), 2)

    def test_one_bad_row_changes_nothing(self):
        import_snapshot("receivables", excel([self.ROW]), day("1405/05/01"))
        for bad in ({"مانده مطالبات": "زیاد"}, {"مانده مطالبات": None}, {}):  # the last one repeats the code
            with self.assertRaises(SnapshotError):
                import_snapshot("receivables", excel([self.ROW, {**self.ROW, **bad}]), day("1405/05/01"))
        self.assertEqual(Receivable.objects.count(), 1)
        with self.assertRaisesMessage(SnapshotError, "مانده مطالبات"):
            import_snapshot("receivables", excel([{"تفصيل طرف مقابل": 1, "عنوان طرف مقابل": "ا"}]), day("1405/05/01"))

    def test_stock_dates_and_blanks(self):
        import_snapshot("stock", excel([{
            "کد کالا": 5, "نام کالا": "پارکت", "واحد سنجش": "متر مربع", "موجودی روز": 2.5, "تاریخ آخرین فروش": "1405/01/31",
            "تاریخ آخرین ورودی": None, "مبلغ موجودی روز": 1e3, "سطح دو کالا": None}]), day("1405/05/01"))
        item = StockItem.objects.get()
        self.assertEqual((item.last_sale, item.last_in, item.value, item.level2), (day("1405/01/31"), None, 1000, ""))

    def test_an_alias_added_later_renames_what_is_stored(self):
        Receivable.objects.create(as_of=day("1405/05/01"), code="1", name="ا", agent="قدیم", balance=1)
        alias = ValueAlias.objects.create(field="agent", raw_value="قدیم", canonical_value="تازه")
        self.assertEqual(recompute.apply_alias(alias), 1)
        self.assertEqual(Receivable.objects.get().agent, "تازه")


@override_settings(STORAGES=PLAIN_STATIC, ALLOWED_HOSTS=["testserver"])
class SnapshotAdminTests(TestCase):
    URL = "/admin/warehouse/receivable/import/"

    def upload(self, browser, as_of="1405/05/01"):
        with mock.patch("core.jalali.today", return_value=jalali.parse("1405/06/01")):
            return browser.post(self.URL, {"as_of": as_of, "file": SimpleUploadedFile("r.xlsx", excel([SnapshotImportTests.ROW]).read())})

    def test_upload(self):
        browser = Client()
        browser.force_login(User.objects.create_superuser("root", password="x"))
        self.assertContains(browser.get(self.URL), "مانده مطالبات")
        self.assertContains(self.upload(browser, as_of="1405/07/01"), "هنوز نرسیده")
        self.assertEqual(Receivable.objects.count(), 0)
        self.assertEqual(self.upload(browser).status_code, 302)
        self.assertEqual(Receivable.objects.get().balance, -1200)
        listing = "/admin/warehouse/receivable/?day="
        self.assertContains(browser.get(listing + "2026-07-23"), "1405/05/01")
        self.assertEqual(browser.get(listing + "nonsense").status_code, 200)
        for name in ("receivable", "stockitem"):
            self.assertContains(browser.get(f"/admin/warehouse/{name}/"), "بارگذاری از اکسل")

    def test_staff_without_the_permission_may_not_upload(self):
        browser = Client()
        browser.force_login(User.objects.create_user("staff", password="x", is_staff=True))
        self.assertEqual(self.upload(browser).status_code, 403)
