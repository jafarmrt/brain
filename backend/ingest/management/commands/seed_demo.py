"""Fill an empty database with synthetic data and demo settings.

For development and demos only. On the company server, target units,
product groups and targets are entered in the admin panel.
"""

import datetime
import random

from django.core.management.base import BaseCommand, CommandError
from django.db.models import F, Max, Q, Sum

from core import jalali
from ingest.pipeline import run_import
from ingest.sources import DataFrameSource
from ingest.synthetic import generate
from targets.mapping import apply_all
from targets.models import ProductGroup, ProductGroupRule, Target, TargetUnit, TargetUnitRule
from warehouse.models import Agent, Customer, Product, Receivable, SalesLine, StockItem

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
        # Earlier years get a different growth, so attainment differs between years.
        for back, factor in ((2, 0.9), (1, 1.08), (0, 1.0)):
            self.create_targets(year - back, growth * factor, detailed=back == 0)
        self.stdout.write(f"{Target.objects.count()} demo targets for {year - 2} to {year}.")
        self.create_receivables_and_stock(jalali.parse(end).togregorian())

    def create_receivables_and_stock(self, as_of, seed=11):
        """Invented balances and stock that fit the synthetic sales."""
        rng = random.Random(seed)
        recent = as_of - datetime.timedelta(days=500)
        bought = Customer.objects.filter(lines__date__gte=recent).annotate(a=Sum("lines__net")).order_by("code")
        balances = []
        for customer in bought:
            chance = rng.random()
            if chance < 0.4:
                share = rng.uniform(0.02, 0.6) if chance < 0.3 else -rng.uniform(0.02, 0.2)
                balances.append(Receivable(as_of=as_of, code=customer.code, name=customer.name,
                                           agent=customer.last_agent, balance=int(max(customer.a, 0) * share)))
        Receivable.objects.bulk_create(balances)
        items = []
        products = Product.objects.filter(kind="product").select_related("uom").annotate(
            last=Max("lines__date", filter=Q(lines__is_return=False)), price=Max("lines__unit_price")).order_by("code")
        for product in products:
            base = {"as_of": as_of, "uom": product.uom.name, **{f"level{i}": getattr(product, f"level{i}") for i in range(5)}}
            # A few colours of each product that sell slowly or not at all, beside the one that sells.
            for n in range(5):
                qty = round(rng.uniform(5, 900 if n == 0 else 150), 1)
                age = rng.choice([40, 130, 250, 420, 800, 1500])
                last_sale = product.last if n == 0 else None if n == 1 else as_of - datetime.timedelta(days=age)
                items.append(StockItem(
                    **base, code=product.code if n == 0 else f"{product.code}-{n}",
                    name=product.name if n == 0 else f"{product.name} رنگ {n}", qty=qty, qty_before=round(qty * rng.uniform(1, 1.3), 1),
                    value=int(qty * product.price * 0.6), last_sale=last_sale,
                    last_in=as_of - datetime.timedelta(days=age + rng.randint(-30, 200)),
                ))
        StockItem.objects.bulk_create(items)
        self.stdout.write(f"{len(balances)} demo balances and {len(items)} products in stock.")

    def create_targets(self, year, growth, detailed):
        """Company, units and product groups; in `detailed` years also agents and unit × agent × product group."""
        goods = SalesLine.objects.filter(product__kind="product", jyear=year - 1)

        company = goods.aggregate(a=Sum("net_ex_tax"), q=Sum("qty_base", filter=Q(uom__family="area")))
        Target.objects.create(year=year, amount=int((company["a"] or 0) * growth), quantity=round(float(company["q"] or 0) * 1.05, 0))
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
            qty = scope.filter(uom__family=group.unit_family).aggregate(q=Sum("qty_base"))["q"] or 0
            Target.objects.create(year=year, product_group=group, amount=int(amount * growth), quantity=round(float(qty) * 1.05, 0))
        if not detailed:
            return
        for agent in Agent.objects.all():
            scope = goods.filter(agent=agent)
            amount = scope.aggregate(a=Sum("net_ex_tax"))["a"] or 0
            if amount <= 0:
                continue
            Target.objects.create(year=year, agent=agent, amount=int(amount * growth))
            # The finest targets, as the company's own target view has them: unit, agent and product group.
            sold = scope.filter(sales_org__target_unit__isnull=False, product__target_group__isnull=False)
            for unit_id, group_id, value, qty in sold.values_list("sales_org__target_unit_id", "product__target_group_id").annotate(
                    a=Sum("net_ex_tax"), q=Sum("qty_base", filter=Q(uom__family=F("product__target_group__unit_family")))).order_by():
                if value > 0:
                    Target.objects.create(year=year, target_unit_id=unit_id, agent=agent, product_group_id=group_id,
                                          amount=int(value * growth), quantity=round(max(float(qty or 0), 0) * 1.05, 0))
