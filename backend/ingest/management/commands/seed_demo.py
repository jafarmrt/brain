"""Fill an empty database with synthetic data and demo settings.

For development and demos only. On the company server, target units,
product groups and targets are entered in the admin panel.
"""

from django.core.management.base import BaseCommand, CommandError
from django.db.models import Q, Sum

from ingest.pipeline import run_import
from ingest.sources import DataFrameSource
from ingest.synthetic import generate
from targets.mapping import apply_all
from targets.models import ProductGroup, ProductGroupRule, Target, TargetUnit, TargetUnitRule
from warehouse.models import Agent, SalesLine

UNITS = [
    ("اداری", [("تهران", "پروژه", "اداری تجاری")]),
    ("مسکونی", [("تهران", "پروژه", "مسکونی")]),
    ("هتلی", [("تهران", "پروژه", "هتلی")]),
    ("نمایندگی", [("تهران", "نمایندگی", "")]),
    ("شوروم", [("تهران", "شوروم", "")]),
    ("آنلاین", [("تهران", "فروش آنلاین", "")]),
    ("اصفهان", [("اصفهان", "", "")]),
    ("تبریز", [("تبریز", "", "")]),
]
GROUPS = [
    ("کاغذ دیواری", "area", [("level2", "کاغذ دیواری رولی"), ("level2", "کاغذ دیواری عریض"), ("level2", "دیوارپوش")]),
    ("پارکت لمینت", "area", [("level2", "پارکت لمینت")]),
    ("کفپوش SPC", "area", [("level2", "کفپوش SPC")]),
    ("موکت", "area", [("level2", "موکت رولی")]),
    ("متعلقات", "length", [("level1", "متعلقات")]),
]


class Command(BaseCommand):
    help = "Load synthetic sales and demo target settings into an empty database."

    def add_arguments(self, parser):
        parser.add_argument("--end", default="1405/08/25")
        parser.add_argument("--invoices-per-year", type=int, default=1500)
        parser.add_argument("--growth", type=float, default=1.45, help="Target = last year's actual × growth.")

    def handle(self, end, invoices_per_year, growth, **options):
        if SalesLine.objects.exists():
            raise CommandError("The database already has sales lines; seed_demo only fills an empty database.")
        for order, (name, rules) in enumerate(UNITS):
            unit = TargetUnit.objects.create(name=name, order=order)
            for org, channel, section in rules:
                TargetUnitRule.objects.create(unit=unit, org=org, channel=channel, section=section)
        for order, (name, family, rules) in enumerate(GROUPS):
            group = ProductGroup.objects.create(name=name, order=order, unit_family=family)
            for field, value in rules:
                ProductGroupRule.objects.create(group=group, field=field, value=value)

        batch = run_import(DataFrameSource(generate(end=end, invoices_per_year=invoices_per_year)))
        self.stdout.write(f"{batch.get_status_display()}: {batch.message}")
        if batch.status == "failed":
            raise CommandError(batch.message)
        apply_all()

        year = int(end[:4])
        goods = SalesLine.objects.filter(product__kind="product", jyear=year - 1)

        company = goods.aggregate(a=Sum("net_ex_tax"), q=Sum("qty_base", filter=Q(product__uom__family="area")))
        Target.objects.create(year=year, amount=int(company["a"] * growth), quantity=round(float(company["q"]) * 1.05, 0))
        for unit in TargetUnit.objects.all():
            scope = goods.filter(sales_org__target_unit=unit)
            total = scope.aggregate(a=Sum("net_ex_tax"))["a"] or 0
            Target.objects.create(year=year, target_unit=unit, amount=int(total * growth))
            by_month = dict(scope.values_list("jmonth").annotate(a=Sum("net_ex_tax")))
            for month in range(1, 13):
                Target.objects.create(year=year, month=month, target_unit=unit,
                                      amount=int((by_month.get(month) or 0) * growth))
        for group in ProductGroup.objects.all():
            scope = goods.filter(product__target_group=group)
            amount = scope.aggregate(a=Sum("net_ex_tax"))["a"] or 0
            qty = scope.filter(product__uom__family=group.unit_family).aggregate(q=Sum("qty_base"))["q"] or 0
            Target.objects.create(year=year, product_group=group, amount=int(amount * growth), quantity=round(float(qty) * 1.05, 0))
        for agent in Agent.objects.all():
            amount = goods.filter(agent=agent).aggregate(a=Sum("net_ex_tax"))["a"] or 0
            if amount:
                Target.objects.create(year=year, agent=agent, amount=int(amount * growth))
        self.stdout.write(f"{Target.objects.count()} demo targets for {year}.")
