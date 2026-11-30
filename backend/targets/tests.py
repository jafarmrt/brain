from django.test import TestCase

from core import jalali
from core.models import SiteSettings
from ingest.pipeline import run_import
from ingest.sources import DataFrameSource
from ingest.testing import frame, sale
from warehouse.models import Agent, Product, SalesOrg

from .attainment import attainment, evaluate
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
