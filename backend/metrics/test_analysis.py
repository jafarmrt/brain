"""Why sales changed, customer rhythm, and the detail tables."""

import csv
import io

from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from core.models import AccessScope, SiteSettings
from ingest.pipeline import run_import
from ingest.sources import DataFrameSource
from ingest.testing import frame, line, refund, sale

from . import customers, drivers


def load(*lines):
    run_import(DataFrameSource(frame(*lines)))


def goods(date, code, qty, amount, **extra):
    return sale(amount, date, product_code=code, product_name=f"کالا {code}", qty=qty, qty2=qty, **extra)


NOW, BEFORE = "1405/02/01", "1404/02/01"
YEAR = {"from": "1405/01/01", "to": "1405/12/29"}


class DriverTests(TestCase):
    def effects(self, **extra):
        return drivers.explain(None, YEAR, **extra)["total"]

    def test_price_only(self):
        load(goods(BEFORE, "A", 10, 1000), goods(NOW, "A", 10, 1500))
        total = self.effects()
        self.assertEqual(total["effects"]["price"], 500)
        self.assertEqual(total["effects"]["quantity"], 0)
        self.assertAlmostEqual(total["price_change_pct"], 50)
        self.assertAlmostEqual(total["quantity_change_pct"], 0)

    def test_quantity_mix_and_price_are_told_apart(self):
        # Last year 10 of A at 100 and 10 of B at 300; this year 5 of A at 110 and 25 of B at 300.
        load(goods(BEFORE, "A", 10, 1000), goods(BEFORE, "B", 10, 3000),
             goods(NOW, "A", 5, 550), goods(NOW, "B", 25, 7500))
        total = self.effects()
        # 10 more units at last year's average price of 200, then a shift to the dearer B.
        self.assertAlmostEqual(total["effects"]["quantity"], 2000)
        self.assertAlmostEqual(total["effects"]["mix"], 2000)
        self.assertAlmostEqual(total["effects"]["price"], 50)
        self.assertAlmostEqual(sum(total["effects"].values()), total["change"])

    def test_units_are_never_mixed(self):
        # Fewer square metres and more metres: each family has its own average price.
        load(goods(BEFORE, "A", 10, 1000), goods(NOW, "A", 5, 500),
             goods(BEFORE, "Q", 100, 100, uom="مترطول"), goods(NOW, "Q", 200, 200, uom="مترطول"))
        total = self.effects()
        self.assertAlmostEqual(total["effects"]["quantity"], -500 + 100)
        self.assertAlmostEqual(total["effects"]["mix"], 0)

    def test_new_gone_and_returned_goods_have_no_price_effect(self):
        load(goods(BEFORE, "OLD", 1, 400), goods(NOW, "NEW", 1, 700),
             goods(BEFORE, "R", 1, 100), refund(30, NOW, product_code="R"))
        total = self.effects()
        self.assertEqual(total["effects"]["new"], 700)
        self.assertEqual(total["effects"]["gone"], -400)
        self.assertEqual(total["effects"]["other"], -130)
        self.assertIsNone(total["price_change_pct"])
        self.assertAlmostEqual(sum(total["effects"].values()), total["change"])

    def test_comparing_collections_finds_the_price_of_replaced_codes(self):
        load(goods(BEFORE, "OLD", 10, 1000, level2="پارکت"), goods(NOW, "NEW", 10, 1300, level2="پارکت"))
        self.assertEqual(self.effects()["effects"]["price"], 0)
        self.assertEqual(self.effects(compare="level4")["effects"]["price"], 300)

    def test_rows_add_up_to_the_total(self):
        load(goods(BEFORE, "A", 10, 1000, level2="پارکت"), goods(NOW, "A", 8, 1200, level2="پارکت"),
             goods(BEFORE, "B", 4, 900, level2="موکت"), goods(NOW, "B", 6, 1000, level2="موکت"))
        result = drivers.explain(None, YEAR, by="level2")
        self.assertEqual({r["label"] for r in result["rows"]}, {"پارکت", "موکت"})
        for name in ("price", "new", "gone", "other"):
            self.assertAlmostEqual(sum(r["effects"][name] for r in result["rows"]), result["total"]["effects"][name])
        shift = lambda e: e["quantity"] + e["mix"]  # noqa: E731
        self.assertAlmostEqual(sum(shift(r["effects"]) for r in result["rows"]), shift(result["total"]["effects"]))

    def test_movers_rank_by_rials_and_keep_lost_customers(self):
        load(sale(10, BEFORE, customer_code="SMALL", customer_name="کوچک"), sale(100, NOW, customer_code="SMALL", customer_name="کوچک"),
             sale(5000, BEFORE, customer_code="BIG", customer_name="بزرگ"), sale(7000, NOW, customer_code="BIG", customer_name="بزرگ"),
             sale(900, BEFORE, customer_code="GONE", customer_name="رفته"))
        result = drivers.movers(None, YEAR, "customer")
        self.assertEqual([r["label"] for r in result["up"]["rows"]], ["بزرگ", "کوچک"])
        self.assertEqual([(r["label"], r["change"]) for r in result["down"]["rows"]], [("رفته", -900)])


class CustomerTests(TestCase):
    """The data ends on 1405/08/01; the period is the year up to then."""

    def setUp(self):
        monthly = ["1404/12/01"] + [f"1405/{m:02d}/01" for m in range(1, 5)]
        load(
            *[sale(100, d, customer_code="LATE", customer_name="ماهانه", agent="الف") for d in monthly],
            *[sale(100, d, customer_code="YEARLY", customer_name="سالانه", agent="ب") for d in ("1402/10/01", "1403/10/01", "1404/10/01")],
            sale(50, "1404/04/01", customer_code="LOST", customer_name="رفته", agent="الف"),
            sale(50, "1398/04/01", customer_code="OLD", customer_name="قدیمی", agent="الف"),
            sale(70, "1405/08/01", customer_code="NEW", customer_name="تازه", agent="ب"),
        )

    def statuses(self, params=None, user=None):
        out = {}
        for status in customers.LISTED:
            for row in customers.overview(user, params or {}, status)["rows"]:
                out[row["code"]] = status
        return out

    def test_everyone_is_compared_with_their_own_rhythm(self):
        # Four months without buying is late for a monthly customer, not for a yearly one.
        self.assertEqual(self.statuses(), {"LATE": "overdue", "YEARLY": "active", "LOST": "lost", "NEW": "new"})

    def test_facts_of_a_late_customer(self):
        row = customers.overview(None, {}, "overdue")["rows"][0]
        self.assertEqual((row["last"], row["days_since"], row["year_amount"]), ("1405/04/01", 123, 500))
        self.assertAlmostEqual(row["interval_days"], (29 + 31 * 3) / 4)

    def test_limits_are_settings(self):
        settings = SiteSettings.load()
        settings.customer_overdue_min_days = 200
        settings.save()
        self.assertEqual(self.statuses()["LATE"], "active")

    def test_past_periods_are_judged_with_what_was_known_then(self):
        self.assertEqual(self.statuses({"year": "1405", "month": "4"})["LATE"], "active")

    def test_a_customer_who_moved_to_another_agent_is_not_late(self):
        load(sale(100, "1405/07/20", customer_code="LATE", customer_name="ماهانه", agent="ب"))
        self.assertNotIn("LATE", self.statuses({"agent": "الف"}))
        self.assertEqual(self.statuses({"agent": "ب"})["LATE"], "active")

    def test_agent_counts(self):
        agents = {a["label"]: a for a in customers.overview(None, {}, "overdue")["agents"]}
        self.assertEqual((agents["الف"]["overdue"], agents["الف"]["lost"], agents["الف"]["customers"]), (1, 1, 2))
        self.assertEqual(agents["ب"]["overdue"], 0)

    def test_profile(self):
        file = customers.profile(None, {}, "YEARLY")
        self.assertEqual([y["year"] for y in file["years"]], [1404, 1403, 1402])
        self.assertEqual((file["first"], file["status"]["name"]), ("1402/10/01", "active"))
        self.assertIsNone(customers.profile(None, {}, "nobody"))


@override_settings(ALLOWED_HOSTS=["testserver"])
class TableTests(TestCase):
    def setUp(self):
        load(
            line(date="1405/02/01", invoice_no="A", gross=1000, deductions=100, net_ex_tax=900, channel="پروژه", org="تهران"),
            line(date="1405/02/03", invoice_no="B", gross=100, deductions=50, net_ex_tax=50, channel="نمایندگی", org="اصفهان",
                 customer_name="=HYPERLINK(1)", customer_code="X"),
            sale(400, "1404/02/02", invoice_no="C", org="تهران"),
            sale(600, "1404/02/20", invoice_no="D", org="تهران"),
        )
        self.admin = User.objects.create_superuser("admin", password="x")
        self.branch = User.objects.create_user("branch", password="x")
        AccessScope.objects.create(user=self.branch, org="اصفهان")
        self.client = APIClient()

    def get(self, path, user=None, **params):
        self.client.force_authenticate(user or self.admin)
        return self.client.get(f"/api/{path}", params)

    def test_matrix_totals_are_weighted(self):
        data = self.get("matrix/", metrics="discount_pct", by="level2", across="channel").json()
        self.assertEqual([c["label"] for c in data["columns"]], ["پروژه", "نمایندگی"])
        self.assertEqual(data["rows"][0]["cells"], [10, 50])
        self.assertAlmostEqual(data["rows"][0]["total"], 150 / 1100 * 100)  # not the 30 a plain average gives
        self.assertEqual(self.get("matrix/", by="channel", across="section").status_code, 400)
        self.assertEqual(self.get("matrix/", by="nope").status_code, 400)

    def test_months_stay_in_calendar_order(self):
        load(sale(5000, "1405/01/20"))
        data = self.get("matrix/", across="month_of_year", **{"from": "1405/01/01", "to": "1405/02/31"}).json()
        self.assertEqual([c["label"] for c in data["columns"]], ["فروردین", "اردیبهشت"])

    def test_daily_shows_days_without_sales_and_compares_to_the_same_day(self):
        data = self.get("daily/").json()
        self.assertEqual((data["year"], data["month"], data["to_day"], len(data["days"])), (1405, 2, 3, 31))
        self.assertEqual([d["value"] for d in data["days"][:4]], [900, 0, 50, None])
        self.assertEqual((data["total"], data["previous"], data["previous_full"]), (950, 400, 1000))
        self.assertEqual(data["days"][0]["weekday"], "سه‌شنبه")  # 1405/02/01 = 21 April 2026

    def test_lines_and_export_respect_the_branch(self):
        self.assertEqual(self.get("lines/", year=1405).json()["count"], 2)
        page = self.get("lines/", self.branch, year=1405).json()
        self.assertEqual((page["count"], page["total"]), (1, 50))
        text = b"".join(self.get("lines.csv", self.branch, year=1405).streaming_content).decode("utf-8-sig")
        rows = list(csv.DictReader(io.StringIO(text)))
        self.assertEqual([r["شماره فاکتور"] for r in rows], ["B"])
        self.assertEqual(rows[0]["مشتری"], "'=HYPERLINK(1)")

    def test_find_an_invoice(self):
        self.assertEqual(self.get("lines/", year=1405, invoice="A").json()["count"], 1)

    def test_every_new_endpoint_needs_login_and_scope(self):
        paths = ["drivers/", "movers/", "customers/", "customers/C1/", "matrix/", "daily/", "lines/", "lines.csv"]
        for path in paths:
            self.assertEqual(APIClient().get(f"/api/{path}").status_code, 403, path)
        self.assertEqual(self.get("customers/C1/", self.branch).status_code, 404)
        self.assertEqual(self.get("drivers/", self.branch, year=1405).json()["total"]["value"], 50)
        movers = self.get("movers/", self.branch, year=1405).json()
        self.assertEqual([r["value"] for r in movers["up"]["rows"]], [50])
        self.assertEqual(self.get("customers/", self.branch, status="nope").status_code, 400)

    def test_drivers_agree_with_the_kpi(self):
        total = self.get("drivers/", year=1405).json()["total"]
        kpi = self.get("kpis/", year=1405, metrics="net_ex_tax").json()["values"]["net_ex_tax"]
        self.assertEqual((total["value"], total["previous"]), (kpi["value"], kpi["previous"]))
        self.assertAlmostEqual(total["change_pct"], kpi["change_pct"])
