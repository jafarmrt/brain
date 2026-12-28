import io

import pandas as pd
from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings

from core import jalali
from core.models import AccessScope, SiteSettings
from ingest.pipeline import run_import
from ingest.sources import DataFrameSource
from ingest.testing import frame, sale
from metrics.tests import PLAIN_STATIC
from warehouse.models import Agent, Product, SalesOrg

from .attainment import attainment, evaluate
from .importing import TargetImportError, import_targets
from .mapping import apply_all
from .models import ProductGroup, ProductGroupRule, Target, TargetUnit, TargetUnitRule


class MappingTests(TestCase):
    def setUp(self):
        run_import(DataFrameSource(frame(
            sale(100, "1404/01/10", org="تهران", channel="پروژه", section="هتلی"),
            sale(100, "1404/01/10", org="تهران", channel="پروژه", section="مسکونی"),
            sale(100, "1404/01/10", org="اصفهان", channel="پروژه", section="هتلی", product_code="P2", level2="موکت"),
        )))

    def test_first_matching_rule_wins(self):
        hotel = TargetUnit.objects.create(name="هتلی", order=1)
        TargetUnitRule.objects.create(unit=hotel, org="تهران", channel="پروژه", section="هتلی")
        branch = TargetUnit.objects.create(name="اصفهان", order=2)
        TargetUnitRule.objects.create(unit=branch, org="اصفهان")
        project = TargetUnit.objects.create(name="پروژه تهران", order=3)
        TargetUnitRule.objects.create(unit=project, org="تهران", channel="پروژه")
        apply_all()
        self.assertEqual(SalesOrg.objects.get(org="تهران", section="هتلی").target_unit, hotel)
        self.assertEqual(SalesOrg.objects.get(org="تهران", section="مسکونی").target_unit, project)
        self.assertEqual(SalesOrg.objects.get(org="اصفهان").target_unit, branch)

    def test_product_group_rules(self):
        group = ProductGroup.objects.create(name="موکت")
        ProductGroupRule.objects.create(group=group, field="level2", value="موکت")
        apply_all()
        self.assertEqual(Product.objects.get(code="P2").target_group, group)
        self.assertIsNone(Product.objects.get(code="P1").target_group)


class AttainmentTests(TestCase):
    def setUp(self):
        SiteSettings.load()

    def test_linear_pace_without_history(self):
        run_import(DataFrameSource(frame(sale(400, "1405/02/15"))))
        target = Target.objects.create(year=1405, amount=1200)
        as_of = jalali.parse("1405/03/31")  # 93 of 365 days
        result = evaluate(target, as_of)
        self.assertEqual(result["pace_basis"], "days")
        self.assertAlmostEqual(result["expected_share_pct"], 93 / 365 * 100, places=6)
        self.assertEqual(result["amount"]["actual"], 400)
        self.assertAlmostEqual(result["amount"]["pace_pct"], 400 / (1200 * 93 / 365) * 100, places=6)
        self.assertEqual(result["amount"]["status"], "ahead")
        self.assertAlmostEqual(result["amount"]["forecast_pct"], 400 / (93 / 365) / 1200 * 100, places=6)

    def test_seasonal_pace_uses_last_years_pattern(self):
        rows = []
        for year in (1402, 1403, 1404):
            for month in range(1, 13):
                rows.append(sale(300 if month == 12 else 100, f"{year}/{month:02d}/05"))
        rows.append(sale(100, "1405/01/05"))
        run_import(DataFrameSource(frame(*rows)))
        target = Target.objects.create(year=1405, amount=1400)
        result = evaluate(target, jalali.parse("1405/01/31"))
        self.assertEqual(result["pace_basis"], "seasonal")
        self.assertAlmostEqual(result["expected_share_pct"], 100 / 1400 * 100, places=6)
        self.assertAlmostEqual(result["amount"]["pace_pct"], 100.0, places=6)

    def test_monthly_targets_define_the_pace(self):
        run_import(DataFrameSource(frame(sale(50, "1405/01/10"))))
        unit = TargetUnit.objects.create(name="کل")
        TargetUnitRule.objects.create(unit=unit)
        apply_all()
        annual = Target.objects.create(year=1405, target_unit=unit, amount=1300)
        for month in range(1, 13):
            Target.objects.create(year=1405, month=month, target_unit=unit, amount=200 if month == 1 else 100)
        result = evaluate(annual, jalali.parse("1405/01/31"))
        self.assertEqual(result["pace_basis"], "monthly_targets")
        self.assertAlmostEqual(result["amount"]["expected_to_date"], 200, places=4)
        self.assertEqual(result["amount"]["status"], "behind")

    def test_targets_by_agent_and_quantity(self):
        run_import(DataFrameSource(frame(
            sale(500, "1405/01/10", agent="الف", qty=20, qty2=20),
            sale(700, "1405/01/10", agent="ب", qty=30, qty2=30),
        )))
        target = Target.objects.create(year=1405, month=1, agent=Agent.objects.get(name="الف"), amount=1000, quantity=40)
        result = evaluate(target, jalali.parse("1405/01/31"))
        self.assertEqual(result["amount"]["actual"], 500)
        self.assertEqual(result["quantity"]["actual"], 20)
        self.assertEqual(result["quantity_unit"], "area")

    def test_services_excluded_by_default(self):
        run_import(DataFrameSource(frame(sale(500, "1405/01/10"),
                                         sale(300, "1405/01/10", product_code="S", level0="هزینه ها و خدمات"))))
        target = Target.objects.create(year=1405, amount=1000)
        self.assertEqual(evaluate(target, jalali.parse("1405/01/31"))["amount"]["actual"], 500)
        settings = SiteSettings.load()
        settings.targets_include_services = True
        settings.save()
        self.assertEqual(evaluate(target, jalali.parse("1405/01/31"))["amount"]["actual"], 800)

    def test_list_filters_by_dimension_and_sorts_behind_first(self):
        run_import(DataFrameSource(frame(sale(100, "1405/01/10", agent="الف"), sale(900, "1405/01/10", agent="ب"))))
        a, b = Agent.objects.get(name="الف"), Agent.objects.get(name="ب")
        Target.objects.create(year=1405, amount=5000)
        Target.objects.create(year=1405, agent=b, amount=1000)
        Target.objects.create(year=1405, agent=a, amount=1000)
        results = attainment(1405, dims=("agent",), as_of=jalali.parse("1405/06/31"))
        self.assertEqual([r["dimensions"]["agent"] for r in results], ["الف", "ب"])
        self.assertEqual(len(attainment(1405, dims=(), as_of=jalali.parse("1405/06/31"))), 1)

    def test_duplicate_target_is_rejected(self):
        from django.core.exceptions import ValidationError

        Target.objects.create(year=1405, amount=1)
        with self.assertRaises(ValidationError):
            Target(year=1405, amount=2).full_clean()
        with self.assertRaises(ValidationError):
            Target(year=1406).full_clean()


class ReviewAttainmentTests(TestCase):
    def test_last_year_includes_30_esfand_of_a_leap_year(self):
        run_import(DataFrameSource(frame(sale(100, "1404/12/29"), sale(40, "1403/12/29"), sale(10, "1403/12/30"))))
        for month in (None, 12):
            result = evaluate(Target(year=1404, month=month, amount=100), jalali.parse("1405/02/01"))
            self.assertEqual(result["amount_vs_last_year_pct"], 100)

    def test_seasonal_pattern_of_a_scope_with_a_quiet_month(self):
        rows = [sale(100, f"{y}/{m:02d}/05", agent="ب") for y in (1403, 1404) for m in range(1, 13)]
        rows += [sale(100, f"{y}/{m:02d}/05", agent="الف") for y in (1403, 1404) for m in range(1, 13) if m > 2]
        rows += [sale(100, "1404/12/05", agent="تازه‌کار")]
        run_import(DataFrameSource(frame(*rows)))
        as_of = jalali.parse("1405/02/31")

        def result(name):
            return evaluate(Target.objects.create(year=1405, agent=Agent.objects.get(name=name), amount=1000), as_of)

        quiet = result("الف")
        # 1403 is the first year of this agent and incomplete, so only 1404 counts.
        self.assertEqual((quiet["pace_basis"], quiet["expected_share_pct"]), ("seasonal", 0))
        self.assertEqual(result("تازه کار")["pace_basis"], "days")

    def test_seasonal_pattern_ignores_years_the_warehouse_does_not_hold_completely(self):
        run_import(DataFrameSource(frame(*[sale(100, f"1404/{m:02d}/05") for m in range(6, 13)], sale(1, "1403/12/01"))))
        self.assertEqual(evaluate(Target(year=1405, amount=1000), jalali.parse("1405/02/31"))["pace_basis"], "days")


class RollupTests(TestCase):
    """Targets entered at the finest level, as in the current target report."""

    AS_OF = jalali.parse("1405/02/31")

    def setUp(self):
        run_import(DataFrameSource(frame(
            sale(60, "1405/01/10", org="تهران", agent="الف", product_code="P1", level2="موکت"),
            sale(40, "1405/01/10", org="اصفهان", agent="ب", product_code="P2", level2="پارکت"),
        )))
        self.units = {}
        for name in ("تهران", "اصفهان"):
            self.units[name] = TargetUnit.objects.create(name=name)
            TargetUnitRule.objects.create(unit=self.units[name], org=name)
        self.groups = {}
        for name in ("موکت", "پارکت"):
            self.groups[name] = ProductGroup.objects.create(name=name)
            ProductGroupRule.objects.create(group=self.groups[name], field="level2", value=name)
        apply_all()

    def add(self, amount, *, months=range(1, 13), unit=None, group=None, agent=None, quantity=None, org=""):
        for month in months:
            Target.objects.create(
                year=1405, month=month, target_unit=self.units.get(unit), product_group=self.groups.get(group),
                agent=Agent.objects.get(name=agent) if agent else None, org=org, amount=amount, quantity=quantity,
            )

    def amounts(self, *dims, month=None, user=None):
        return {r["label"]: (r["amount"] or r["quantity"])["target"]
                for r in attainment(1405, month=month, dims=dims, as_of=self.AS_OF, user=user)}

    def test_finest_level_only(self):
        self.add(10, unit="تهران", group="موکت", agent="الف")
        self.add(5, unit="تهران", group="پارکت")  # not divided among agents
        self.add(20, unit="اصفهان", group="پارکت", agent="ب")
        self.assertEqual(self.amounts(), {"کل شرکت": 35 * 12})
        self.assertEqual(self.amounts(month=2), {"کل شرکت": 35})
        self.assertEqual(self.amounts("target_unit"), {"تهران": 180, "اصفهان": 240})
        self.assertEqual(self.amounts("product_group", month=1), {"موکت": 10, "پارکت": 25})
        self.assertEqual(self.amounts("agent"), {"الف": 120, "ب": 240})
        company = attainment(1405, dims=(), as_of=self.AS_OF)[0]
        self.assertEqual((company["id"], company["derived"], company["derived_count"]), (None, True, 36))
        self.assertEqual((company["amount"]["actual"], company["pace_basis"]), (100, "monthly_targets"))
        self.assertAlmostEqual(company["expected_share_pct"], 2 / 12 * 100)

    def test_a_coarser_target_is_the_total(self):
        self.add(10, unit="تهران", group="موکت")
        self.add(7, unit="تهران", group="پارکت")
        self.add(100, unit="تهران")
        self.assertEqual(self.amounts("target_unit", month=1), {"تهران": 100})
        self.assertEqual(self.amounts(month=1), {"کل شرکت": 100})
        Target.objects.create(year=1405, amount=5000)
        own = attainment(1405, dims=(), as_of=self.AS_OF)[0]
        self.assertEqual((own["amount"]["target"], own["derived"], own["derived_count"]), (5000, False, 0))
        self.assertIsNotNone(own["id"])

    def test_overlapping_sets_are_not_added_together(self):
        self.add(60, unit="تهران")
        self.add(40, unit="اصفهان")
        self.add(55, group="موکت")
        self.add(45, group="پارکت")
        self.add(100, agent="الف")
        self.assertEqual(self.amounts(month=1), {"کل شرکت": 100})

    def test_annual_and_monthly_targets_complete_each_other(self):
        self.add(10, unit="تهران", group="موکت")
        self.add(10, unit="اصفهان", group="موکت")
        Target.objects.create(year=1405, target_unit=self.units["تهران"], amount=500)
        self.assertEqual(self.amounts("target_unit"), {"تهران": 500, "اصفهان": 120})
        self.assertEqual(self.amounts(), {"کل شرکت": 620})

    def test_part_of_a_year_is_not_a_year(self):
        self.add(10, unit="تهران", months=range(1, 7))
        self.assertEqual(self.amounts("target_unit"), {})
        self.assertEqual(self.amounts("target_unit", month=6), {"تهران": 10})

    def test_quantities_of_different_unit_families_are_not_added(self):
        self.groups["پارکت"].unit_family = "count"
        self.groups["پارکت"].save()
        self.add(None, group="موکت", quantity=3, months=[1])
        self.add(None, group="پارکت", quantity=400, months=[1])
        self.assertEqual(self.amounts(month=1), {"کل شرکت": 3})

    def test_without_dims_only_entered_targets_are_listed(self):
        self.add(10, unit="تهران", group="موکت", months=[1])
        self.assertEqual(len(attainment(1405, month=1, as_of=self.AS_OF)), 1)
        self.assertEqual(attainment(1405, as_of=self.AS_OF), [])

    def test_branch_user_sees_only_targets_inside_the_branch(self):
        self.add(10, unit="تهران", group="موکت", agent="الف", org="تهران")
        self.add(20, unit="اصفهان", group="پارکت", agent="ب", org="اصفهان")
        self.add(1000, months=[1])
        user = User.objects.create_user("branch")
        AccessScope.objects.create(user=user, org="اصفهان")
        self.assertEqual(self.amounts(month=1, user=user), {})
        self.assertEqual(self.amounts("product_group", month=1, user=user), {})
        self.assertEqual(self.amounts("target_unit", month=1, user=user), {"اصفهان": 20})
        self.assertEqual(self.amounts("org", month=1, user=user), {"اصفهان": 20})
        self.assertEqual(self.amounts("agent", month=1, user=user), {"ب": 20})
        self.assertEqual([r["amount"]["target"] for r in attainment(1405, month=1, as_of=self.AS_OF, user=user)], [20])
        # An agent who also sells for another branch has a target that covers both.
        run_import(DataFrameSource(frame(sale(1, "1405/01/11", org="تهران", agent="ب", product_code="P2", level2="پارکت"))))
        self.assertEqual(self.amounts("agent", month=1, user=user), {})
        nobody = User.objects.create_user("nobody")
        self.assertEqual(attainment(1405, month=1, as_of=self.AS_OF, user=nobody), [])


class TargetImportTests(TestCase):
    def setUp(self):
        self.unit = TargetUnit.objects.create(name="نمايندگي")  # typed with Arabic letters
        self.group = ProductGroup.objects.create(name="موکت")
        self.agent = Agent.objects.create(name="الف")

    def file(self, *rows):
        out = io.BytesIO()
        pd.DataFrame(rows).to_excel(out, index=False)
        out.seek(0)
        return out

    def row(self, **changes):
        return {"سال": 1405, "ماه": 1, "تیم فروش": "نمایندگی", "گروه کالا": "موکت", "BrokerName": "الف",
                "مبلغ هدف": 100, "مقدار هدف": 5, **changes}

    def test_creates_then_updates(self):
        result = import_targets(self.file(self.row(), self.row(**{"ماه": None, "BrokerName": None, "مبلغ هدف": "۱٬۲۰۰"})))
        self.assertEqual(result.created, 2)
        annual = Target.objects.get(month=None)
        self.assertEqual((annual.amount, annual.target_unit, annual.product_group, annual.agent), (1200, self.unit, self.group, None))
        result = import_targets(self.file(self.row(**{"مبلغ هدف": 150})))
        self.assertEqual((result.created, result.updated, result.not_in_file), (0, 1, 1))
        self.assertEqual(Target.objects.get(month=1).amount, 150)
        self.assertEqual(import_targets(self.file(self.row(**{"مبلغ هدف": 150}))).unchanged, 1)

    def test_nothing_is_saved_when_a_row_is_wrong(self):
        for changes, text in (({"تیم فروش": "ناشناس"}, "ناشناس"), ({"ماه": 13}, "ردیف 3"), ({"سال": None}, "ردیف 3"),
                              ({"مبلغ هدف": "x"}, "عدد نیست"), ({"مبلغ هدف": -1}, "منفی"), ({}, "ردیف 2"),
                              ({"مبلغ هدف": None, "مقدار هدف": None}, "نه مبلغ")):
            with self.assertRaisesMessage(TargetImportError, text):
                import_targets(self.file(self.row(), self.row(**changes)))
        with self.assertRaisesMessage(TargetImportError, "سال"):
            import_targets(self.file({"ماه": 1, "مبلغ هدف": 1}))
        self.assertFalse(Target.objects.exists())

    def test_rows_without_an_agent_beside_rows_with_one(self):
        rows = self.row(), self.row(**{"BrokerName": None, "مبلغ هدف": 30, "مقدار هدف": 1})
        with self.assertRaisesMessage(TargetImportError, "بدون واسط"):
            import_targets(self.file(*rows))
        import_targets(self.file(*rows), no_agent="rest")
        self.assertEqual((Target.objects.get(agent=None).amount, Target.objects.get(agent=None).quantity), (130, 6))
        import_targets(self.file(*rows), no_agent="total")
        self.assertEqual(Target.objects.get(agent=None).amount, 30)

    def test_new_agents_are_reported(self):
        self.assertEqual(import_targets(self.file(self.row(BrokerName="تازه"))).new_agents, ["تازه"])

    @override_settings(STORAGES=PLAIN_STATIC)
    def test_admin_page(self):
        self.client.force_login(User.objects.create_superuser("admin", password="x"))
        url = "/admin/targets/target/import/"
        self.assertContains(self.client.get("/admin/targets/target/"), url)
        self.assertContains(self.client.get(url), "تیم فروش")
        good = SimpleUploadedFile("t.xlsx", self.file(self.row()).read())
        self.assertRedirects(self.client.post(url, {"file": good}), "/admin/targets/target/")
        self.assertEqual(Target.objects.count(), 1)
        broken = SimpleUploadedFile("t.xlsx", b"not a workbook")
        self.assertContains(self.client.post(url, {"file": broken}), "فایل خوانده نشد")
        self.client.force_login(User.objects.create_user("clerk", password="x", is_staff=True))
        self.assertEqual(self.client.get(url).status_code, 403)
