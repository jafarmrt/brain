from django.contrib.auth.models import Permission, User
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from core.models import AccessScope
from ingest.pipeline import run_import
from ingest.sources import DataFrameSource
from ingest.testing import frame, line, sale

from . import query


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
