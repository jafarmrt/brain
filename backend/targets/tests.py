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

from . import board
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

    def sell_outside_a_unit(self):
        run_import(DataFrameSource(frame(
            sale(500, "1405/01/10", agent="الف"),
            sale(200, "1405/01/10", agent="الف", channel="تامین تولید", section="تامین تولید"),
        )))

    def test_sales_outside_the_target_units_do_not_count(self):
        self.sell_outside_a_unit()
        as_of = jalali.parse("1405/01/31")
        company = Target.objects.create(year=1405, amount=1000)
        agent = Target.objects.create(year=1405, agent=Agent.objects.get(name="الف"), amount=1000)
        # Without any unit there is nothing to go by: everything counts.
        result = evaluate(company, as_of)
        self.assertEqual((result["amount"]["actual"], result["outside_units"]), (700, 0))

        unit = TargetUnit.objects.create(name="پروژه")
        TargetUnitRule.objects.create(unit=unit, channel="پروژه")
        apply_all()
        result = evaluate(company, as_of)
        self.assertEqual((result["amount"]["actual"], result["outside_units"]), (500, 200))
        result = evaluate(agent, as_of)
        self.assertEqual((result["amount"]["actual"], result["outside_units"]), (500, None))
        progress = board.progress(1405, as_of=as_of)
        self.assertEqual((progress["total"]["actual"], progress["units_only"]), (500, True))

        settings = SiteSettings.load()
        settings.targets_only_in_units = False
        settings.save()
        result = evaluate(company, as_of)
        self.assertEqual((result["amount"]["actual"], result["outside_units"]), (700, 0))
        progress = board.progress(1405, as_of=as_of)
        self.assertEqual((progress["total"]["actual"], progress["units_only"]), (700, False))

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


class TargetFixture:
    """Two branches, two units, two groups and an agent in each."""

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


class RollupTests(TargetFixture, TestCase):
    """Targets entered at the finest level, as in the current target report."""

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


class BoardTests(TargetFixture, TestCase):
    """The tables of the target page, which must agree with `attainment` everywhere."""

    def grid(self, rows, column, **options):
        return board.grid(1405, rows, column, as_of=options.pop("as_of", self.AS_OF), **options)

    def branch_user(self, org="تهران"):
        user = User.objects.create_user("branch", password="x")
        AccessScope.objects.create(user=user, org=org)
        return user

    def seed(self, amount=500, quantity=90):
        self.add(10, unit="تهران", group="موکت", agent="الف", quantity=3)
        self.add(5, unit="تهران", group="پارکت")
        self.add(20, unit="اصفهان", group="پارکت", agent="ب", quantity=4)
        Target.objects.create(year=1405, amount=amount, quantity=quantity)

    def test_every_cell_agrees_with_the_attainment_page(self):
        # The company target is the sum of the monthly ones. If it is not, a month alone shows
        # that sum on the attainment page, and the tables show a share of the annual target.
        self.seed(amount=420, quantity=84)
        fields = ("target", "actual", "attainment_pct", "expected_to_date", "pace_pct", "status")
        checked = 0
        for user in (None, self.branch_user()):
            for measure in board.MEASURES:
                table = board.Board(1405, measure=measure, as_of=self.AS_OF, user=user)
                for dims in ((), ("target_unit",), ("product_group",), ("agent",), ("target_unit", "product_group"),
                             ("product_group", "agent")):
                    known = board.names()
                    cells = {frozenset(board._public_filter(c["scope"], known).items()): c for c in table.cells(dims).values()}
                    for month in (None, 1, 2, 5):
                        for result in attainment(1405, month=month, dims=dims, as_of=self.AS_OF, user=user):
                            if result[measure] is None:
                                continue
                            cell = cells[frozenset(result["filter"].items())]
                            block = table.month_cell(cell, month) if month else cell["year"]
                            for field in fields:
                                with self.subTest(dims=dims, month=month, measure=measure, field=field):
                                    if isinstance(result[measure][field], str):
                                        self.assertEqual(block[field], result[measure][field])
                                    else:
                                        self.assertAlmostEqual(block[field] or 0, float(result[measure][field] or 0))
                            checked += 1
        self.assertGreater(checked, 40)

    def test_grid(self):
        self.seed()
        table = self.grid(["target_unit", "agent"], "product_group")
        self.assertEqual([(r["label"], r["level"]) for r in table["rows"]],
                         [("اصفهان", 0), ("ب", 1), ("تهران", 0), ("الف", 1)])
        columns = [c["label"] for c in table["columns"]]
        tehran = dict(zip(columns, table["rows"][2]["cells"]))
        self.assertEqual((tehran["موکت"]["target"], tehran["موکت"]["actual"]), (120, 60))
        self.assertEqual((tehran["پارکت"]["target"], tehran["پارکت"]["actual"]), (60, 0))
        self.assertIsNone(dict(zip(columns, table["rows"][3]["cells"]))["پارکت"])  # no target, so no 0%
        # The company's own target, not the sum of the rows.
        self.assertEqual(table["total"]["total"]["target"], 500)

    def test_grid_by_month(self):
        self.seed()
        row = self.grid(["target_unit"], "month")["rows"][1]
        self.assertEqual([c["target"] for c in row["cells"]], [15] * 12)
        self.assertEqual([c["started"] for c in row["cells"]], [True, True] + [False] * 10)
        row = self.grid(["target_unit"], "month", cumulative=True)["rows"][1]
        self.assertEqual([c["target"] for c in row["cells"]], [15 * m for m in range(1, 13)])
        self.assertEqual(row["cells"][1]["actual"], 60)
        one = self.grid(["target_unit"], "product_group", month=2)["rows"][1]
        self.assertEqual((one["total"]["target"], one["total"]["actual"]), (15, 0))

    def test_grid_rejects_the_same_dimension_twice(self):
        for rows, column in ((["agent"], "agent"), (["agent", "agent"], "month"), (["customer"], "month"), ([], "month")):
            with self.subTest(rows=rows), self.assertRaises(KeyError):
                self.grid(rows, column)

    def test_sales_without_a_target_are_mentioned(self):
        self.add(10, agent="الف")
        Target.objects.create(year=1405, amount=500)
        table = self.grid(["agent"], "month")
        self.assertEqual([r["label"] for r in table["rows"]], ["الف"])
        self.assertEqual(table["without_target"], 40)

    def test_a_zero_target_has_no_percentage(self):
        Target.objects.create(year=1405, agent=Agent.objects.get(name="الف"), amount=0)
        total = self.grid(["agent"], "month")["rows"][0]["total"]
        self.assertEqual((total["attainment_pct"], total["pace_pct"], total["status"]), (None, None, "no_data"))

    def test_progress_spreads_an_annual_target(self):
        Target.objects.create(year=1405, amount=3650)
        data = board.progress(1405, as_of=self.AS_OF)
        self.assertEqual((data["basis"], data["entered_months"]), ("days", False))
        self.assertAlmostEqual(data["months"][0]["own"]["target"], 310)
        self.assertAlmostEqual(data["months"][11]["running"]["target"], 3650)
        self.assertEqual(data["months"][0]["running"]["actual"], 100)

    def test_unit_months_that_make_up_the_year_are_the_company_plan(self):
        self.add(60, unit="تهران", months=range(1, 7))
        self.add(20, unit="تهران", months=range(7, 13))
        company = Target.objects.create(year=1405, amount=480)
        self.assertEqual(attainment(1405, dims=(), as_of=self.AS_OF)[0]["amount"]["expected_to_date"], 120)
        data = board.progress(1405, as_of=self.AS_OF)
        self.assertEqual((data["entered_months"], data["months"][7]["own"]["target"]), (True, 20))
        # Months of one unit say nothing about a company target that is much larger.
        company.amount = 5000
        company.save()
        self.assertEqual(attainment(1405, dims=(), as_of=self.AS_OF)[0]["pace_basis"], "days")
        self.assertFalse(board.progress(1405, as_of=self.AS_OF)["entered_months"])

    def test_progress_of_one_agent_beside_last_year(self):
        run_import(DataFrameSource(frame(sale(30, "1404/01/15", org="تهران", agent="الف", product_code="P1", level2="موکت"))))
        self.seed()
        agent = Agent.objects.get(name="الف")
        Target.objects.create(year=1404, agent=agent, amount=60)
        data = board.progress(1405, as_of=self.AS_OF, base={"agent": agent.id})
        self.assertEqual((data["months"][0]["previous"], data["total"]["target"]), (30, 120))
        self.assertEqual([(y["year"], y["attainment_pct"], y["complete"]) for y in data["years"]],
                         [(1404, 50, True), (1405, 50, False)])

    def test_report(self):
        run_import(DataFrameSource(frame(
            sale(30, "1404/01/15", org="تهران", agent="الف", product_code="P1", level2="موکت"),
            sale(99, "1404/03/15", org="تهران", agent="الف", product_code="P1", level2="موکت"),  # after the period
        )))
        self.seed()
        data = board.report(1405, "product_group", month=1, as_of=self.AS_OF)
        rows = {r["label"]: r for r in data["rows"]}
        carpet = rows["موکت"]
        self.assertTrue(data["month_complete"])
        self.assertEqual((carpet["year_target"], carpet["month"]["target"], carpet["month"]["actual"]), (120, 10, 60))
        self.assertEqual((carpet["period"]["expected_to_date"], carpet["period_previous"], carpet["period_change_pct"]), (10, 30, 100))
        with self.assertRaises(KeyError):
            board.report(1405, "customer", as_of=self.AS_OF)

    def test_branch_user_sees_only_targets_inside_the_branch(self):
        self.seed()
        user = self.branch_user()
        table = self.grid(["target_unit"], "product_group", user=user)
        self.assertEqual([r["label"] for r in table["rows"]], ["تهران"])
        self.assertIsNone(table["total"])
        self.assertEqual({k: [o["label"] for o in v] for k, v in table["options"].items()},
                         {"target_unit": ["تهران"], "product_group": [], "agent": ["الف"], "org": []})
        self.assertEqual(board.progress(1405, as_of=self.AS_OF, user=user)["months"], [])
        other = board.progress(1405, as_of=self.AS_OF, user=user, base={"target_unit": self.units["اصفهان"].id})
        self.assertEqual((other["months"], other["years"], other["total"]), ([], [], None))

    def test_api(self):
        self.seed()
        self.client.force_login(User.objects.create_user("all", password="x"))
        unit = self.units["تهران"].id
        for path, status in (
            ("progress/", 200), (f"progress/?target_unit={unit}&measure=quantity", 200), ("progress/?agent=ناشناس", 200),
            ("grid/?by=agent&across=product_group&month=1&cumulative=1", 200), ("report/?by=agent", 200),
            ("progress/?measure=x", 400), ("progress/?target_unit=1,2", 400), ("grid/?by=agent&across=agent", 400), ("report/?by=city", 400),
        ):
            with self.subTest(path=path):
                self.assertEqual(self.client.get(f"/api/targets/{path}").status_code, status)
        self.client.logout()
        self.assertEqual(self.client.get("/api/targets/grid/").status_code, 403)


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
