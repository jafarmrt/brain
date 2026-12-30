from django.contrib.auth.models import Permission, User
from django.test import Client, TestCase, override_settings
from rest_framework.test import APIClient

from core.models import AccessScope
from ingest.pipeline import run_import
from ingest.sources import DataFrameSource
from ingest.testing import frame, line, refund, sale
from targets.mapping import apply_all
from targets.models import TargetUnit, TargetUnitRule

from . import query

# Admin pages need no collected static files in tests.
PLAIN_STATIC = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
}


def load():
    run_import(DataFrameSource(frame(
        sale(1000, "1405/02/01", org="تهران", invoice_no="A"),
        sale(500, "1405/02/02", org="اصفهان", invoice_no="B", customer_code="C2"),
        line(date="1405/02/03", doc_type="فاکتور برگشتی", invoice_no="R", qty=-1, gross=-100, additions=0,
             deductions=0, net=-100, net_ex_tax=-100, org="تهران"),
        sale(800, "1404/02/01", org="تهران", invoice_no="OLD"),
        sale(300, "1405/02/01", product_code="S", level0="هزینه ها و خدمات", invoice_no="SV"),
    )))


@override_settings(ALLOWED_HOSTS=["testserver"])
class MetricTests(TestCase):
    def setUp(self):
        load()
        self.admin = User.objects.create_superuser("admin", password="x")

    def params(self, **extra):
        return {"from": "1405/01/01", "to": "1405/12/29", **extra}

    def test_core_metrics(self):
        period = query.resolve_period(self.params())
        values = query.compute(["net_ex_tax", "sales_ex_tax", "returns_ex_tax", "return_ratio", "invoice_count", "customer_count"],
                               query.lines(self.admin, self.params(), period))
        self.assertEqual(values["net_ex_tax"], 1400)  # services excluded by default
        self.assertEqual(values["sales_ex_tax"], 1500)
        self.assertEqual(values["returns_ex_tax"], -100)
        self.assertAlmostEqual(values["return_ratio"], 100 / 1500 * 100)
        self.assertEqual(values["invoice_count"], 2)
        self.assertEqual(values["customer_count"], 2)

    def test_kind_filter(self):
        period = query.resolve_period(self.params())
        services = query.compute(["net_ex_tax"], query.lines(self.admin, self.params(kind="service"), period))
        everything = query.compute(["net_ex_tax"], query.lines(self.admin, self.params(kind="all"), period))
        self.assertEqual(services["net_ex_tax"], 300)
        self.assertEqual(everything["net_ex_tax"], 1700)

    def test_a_service_invoice_with_the_number_of_a_goods_invoice_is_another_invoice(self):
        run_import(DataFrameSource(frame(
            sale(100, "1405/02/01", invoice_no="F1405-1"), sale(100, "1405/02/01", invoice_no="F1405-1"),
            sale(100, "1405/02/09", invoice_no="F1405-1", product_code="S", level0="هزینه ها و خدمات"),
        )))
        period = query.resolve_period(self.params())
        count = {kind: query.compute(["invoice_count"], query.lines(self.admin, self.params(kind=kind), period))["invoice_count"]
                 for kind in ("product", "service", "all")}
        self.assertEqual(count["all"], count["product"] + count["service"])

    def test_running_year_compares_with_same_period_last_year(self):
        period = query.resolve_period({"year": "1405"})
        self.assertEqual(period.end.strftime("%Y/%m/%d"), "1405/02/03")  # latest data date
        result = query.kpis(self.admin, {"year": "1405", "org": "تهران"}, ["net_ex_tax"])
        self.assertEqual(result["previous_period"], {"from": "1404/01/01", "to": "1404/02/03"})
        self.assertEqual(result["values"]["net_ex_tax"]["value"], 900)
        self.assertEqual(result["values"]["net_ex_tax"]["previous"], 800)
        self.assertAlmostEqual(result["values"]["net_ex_tax"]["change_pct"], 12.5)

    def test_branch_access_scope(self):
        user = User.objects.create_user("branch_user", password="x")
        AccessScope.objects.create(user=user, org="اصفهان")
        period = query.resolve_period(self.params())
        self.assertEqual(query.compute(["net_ex_tax"], query.lines(user, self.params(), period))["net_ex_tax"], 500)
        nobody = User.objects.create_user("nobody", password="x")
        self.assertIsNone(query.compute(["net_ex_tax"], query.lines(nobody, self.params(), period))["net_ex_tax"])
        nobody.user_permissions.add(Permission.objects.get(codename="view_all_data"))
        nobody = User.objects.get(pk=nobody.pk)
        self.assertEqual(query.compute(["net_ex_tax"], query.lines(nobody, self.params(), period))["net_ex_tax"], 1400)

    def test_api_requires_login(self):
        self.assertEqual(APIClient().get("/api/kpis/").status_code, 403)

    def test_api_endpoints(self):
        client = APIClient()
        client.force_authenticate(self.admin)
        kpis = client.get("/api/kpis/", {"year": 1405, "metrics": "net_ex_tax,margin_pct"}).json()
        self.assertEqual(kpis["values"]["net_ex_tax"]["value"], 1400)
        self.assertEqual(kpis["warnings"][0]["code"], "cost_coverage")
        rows = client.get("/api/breakdown/", {"year": 1405, "by": "org"}).json()["rows"]
        self.assertEqual([r["key"]["sales_org__org"] for r in rows], ["تهران", "اصفهان"])
        self.assertEqual(client.get("/api/kpis/", {"metrics": "nope"}).status_code, 400)
        self.assertEqual(client.get("/api/breakdown/", {"by": "nope"}).status_code, 400)
        series = client.get("/api/timeseries/", {"years": "1404,1405"}).json()["rows"]
        self.assertEqual({(r["year"], r["month"]) for r in series}, {(1404, 2), (1405, 2)})
        self.assertEqual(client.get("/api/filters/").json()["years"], [1404, 1405])
        self.assertEqual(client.get("/api/data-quality/").json()["batch"]["rows_loaded"], 5)
        self.assertEqual(client.get("/api/targets/attainment/", {"dims": "bad"}).status_code, 400)
        self.assertEqual(client.get("/api/targets/attainment/", {"dims": "company"}).status_code, 200)
        drill = client.get("/api/breakdown/", {"year": 1405, "by": "org"}).json()
        self.assertEqual(drill["rows"][0]["label"], "تهران")
        self.assertEqual(drill["rows"][0]["filter"], {"org": "تهران"})
        self.assertAlmostEqual(sum(r["share_pct"] for r in drill["rows"]), 100)
        self.assertEqual(client.get("/api/me/").json()["can_admin"], True)
        self.assertEqual(len(client.get("/api/metrics/").json()) > 10, True)


@override_settings(ALLOWED_HOSTS=["testserver"])
class ReviewTests(TestCase):
    """Cases found in the phase 1 review."""

    def setUp(self):
        self.client = APIClient(raise_request_exception=False)
        self.client.force_authenticate(User.objects.create_superuser("admin", password="x"))

    def kpis(self, metrics, **params):
        values = self.client.get("/api/kpis/", {"metrics": metrics, **params}).json()["values"]
        return {name: (v["value"], v["previous"]) for name, v in values.items()}

    def test_gross_margin_with_either_sign_of_unit_cost(self):
        # Ten sold at 100 that cost 60, two returned: 8 × (100 − 60) = 320.
        for sale_cost, return_cost in ((60, 60), (-60, 60)):
            run_import(DataFrameSource(frame(
                sale(1000, "1404/02/01", line_id="s", qty=10, qty2=10, unit_cost=sale_cost),
                refund(200, "1404/02/02", line_id="r", qty=-2, qty2=-2, unit_cost=return_cost),
            )))
            values = self.kpis("gross_margin,margin_pct", year=1404)
            self.assertEqual(values["gross_margin"][0], 320)
            self.assertAlmostEqual(values["margin_pct"][0], 40)

    def test_zero_unit_cost_means_not_recorded(self):
        run_import(DataFrameSource(frame(sale(1000, "1404/02/01", qty=10, unit_cost=0),
                                         sale(1000, "1404/02/01", qty=10, unit_cost=-40))))
        values = self.kpis("gross_margin,cost_coverage_pct", year=1404)
        self.assertEqual((values["gross_margin"][0], values["cost_coverage_pct"][0]), (600, 50))

    def test_last_day_of_a_leap_year_is_compared(self):
        run_import(DataFrameSource(frame(
            sale(1, "1405/02/01"), sale(100, "1404/12/29"), sale(100, "1403/12/29"), sale(900, "1403/12/30"),
        )))
        self.assertEqual(self.kpis("net_ex_tax", year=1404)["net_ex_tax"], (100, 1000))
        self.assertEqual(self.kpis("net_ex_tax", year=1404, month=12)["net_ex_tax"], (100, 1000))

    def test_breakdown_keeps_those_who_stopped_buying(self):
        run_import(DataFrameSource(frame(
            sale(100, "1405/02/01", agent="الف"), sale(50, "1404/01/10", agent="الف"), sale(500, "1404/01/10", agent="ب"),
            sale(70, "1404/11/10", agent="پ"),  # after the compared period
        )))
        data = self.client.get("/api/breakdown/", {"year": 1405, "by": "agent",
                                                   "metrics": "net_ex_tax,return_ratio,customer_count"}).json()
        rows = {r["label"]: r for r in data["rows"]}
        self.assertEqual(list(rows), ["الف", "ب"])
        lost = rows["ب"]
        self.assertEqual(lost["values"], {"net_ex_tax": 0, "return_ratio": None, "customer_count": 0})
        self.assertEqual((lost["previous"]["net_ex_tax"], lost["change_pct"]["net_ex_tax"], lost["share_pct"]), (500, -100, 0))
        self.assertEqual(lost["filter"], {"agent": "ب"})
        self.assertEqual(sum(r["previous"]["net_ex_tax"] for r in data["rows"]), self.kpis("net_ex_tax", year=1405)["net_ex_tax"][1])

    def test_months_are_compared_with_the_same_month_last_year(self):
        run_import(DataFrameSource(frame(sale(100, "1405/01/05"), sale(30, "1405/02/20"), sale(80, "1404/01/05"))))
        rows = self.client.get("/api/breakdown/", {"year": 1405, "by": "month"}).json()["rows"]
        self.assertEqual({r["key"]["jmonth"]: r["previous"]["net_ex_tax"] for r in rows}, {1: 80, 2: None})

    def test_section_drill_down_stays_in_its_channel(self):
        run_import(DataFrameSource(frame(sale(10, "1405/02/01", channel="پروژه"), sale(7, "1405/02/01", channel="نمایندگی"))))
        rows = self.client.get("/api/breakdown/", {"year": 1405, "by": "section"}).json()["rows"]
        self.assertEqual(rows[0]["filter"], {"channel": "پروژه", "section": "مسکونی"})
        self.assertEqual(self.kpis("net_ex_tax", year=1405, **rows[0]["filter"])["net_ex_tax"][0], rows[0]["values"]["net_ex_tax"])

    def test_product_sold_in_two_units(self):
        run_import(DataFrameSource(frame(sale(1, "1405/01/01", uom="متر مربع", qty=100, qty2=100),
                                         sale(1, "1405/02/01", uom="عدد", qty=3, qty2=3))))
        values = self.kpis("qty_area,qty_count", year=1405)
        self.assertEqual((values["qty_area"][0], values["qty_count"][0]), (100, 3))

    def test_bad_parameters_are_explained(self):
        run_import(DataFrameSource(frame(sale(1, "1405/01/01"))))
        for params in ({"year": "abc"}, {"year": 1405, "month": 13}, {"from": "x", "to": "1405/01/01"},
                       {"from": "1405/01/01"}, {"from": "1405/02/01", "to": "1405/01/01"}, {"product_group": "x"},
                       {"target_unit": "1,x"}, {"kind": "foo"}):
            for path in ("kpis", "breakdown"):
                response = self.client.get(f"/api/{path}/", params)
                self.assertEqual(response.status_code, 400, (path, params))
                self.assertIn("نامعتبر" if "from" not in params or "to" in params and params["from"] == "x" else "تا تاریخ",
                              response.json()[0])
        self.assertEqual(self.client.get("/api/timeseries/", {"years": "1404,x"}).status_code, 400)
        self.assertEqual(self.client.get("/api/targets/attainment/", {"as_of": "x"}).status_code, 400)

    def test_branch_user_sees_no_values_of_other_branches(self):
        run_import(DataFrameSource(frame(sale(1, "1405/01/01", org="تهران"), sale(1, "1405/01/01", org="اصفهان"))))
        for name in ("تهران", "اصفهان"):
            TargetUnitRule.objects.create(unit=TargetUnit.objects.create(name=name), org=name)
        apply_all()
        run_import(DataFrameSource(frame(sale(1, "1405/01/01", org="تهران", channel="تازه"))))
        self.assertTrue(any(i["samples"] for i in self.client.get("/api/data-quality/").json()["issues"]))
        user = User.objects.create_user("branch", password="x")
        AccessScope.objects.create(user=user, org="اصفهان")
        self.client.force_authenticate(user)
        report = self.client.get("/api/data-quality/").json()
        self.assertTrue(report["issues"])
        self.assertFalse(any(i["samples"] for i in report["issues"]))
        self.assertEqual(report["batch"]["message"], "")
        self.assertEqual([u["name"] for u in self.client.get("/api/filters/").json()["target_units"]], ["اصفهان"])

    @override_settings(STORAGES=PLAIN_STATIC)
    def test_admin_lists_follow_branch_access(self):
        run_import(DataFrameSource(frame(sale(1, "1405/01/01", org="تهران", customer_code="T"),
                                         sale(1, "1405/01/01", org="اصفهان", customer_code="I"))))
        user = User.objects.create_user("clerk", password="x", is_staff=True)
        user.user_permissions.set(Permission.objects.filter(codename__in=["view_salesline", "view_customer", "view_salesorg"]))
        AccessScope.objects.create(user=user, org="اصفهان")
        browser = Client()
        browser.force_login(user)
        for model in ("salesline", "customer", "salesorg"):
            page = browser.get(f"/admin/warehouse/{model}/")
            self.assertEqual(page.context["cl"].result_count, 1, model)
