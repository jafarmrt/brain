from decimal import Decimal

from django.test import TestCase

from core.models import SiteSettings, UnitOfMeasure, ValueAlias
from warehouse.models import Customer, Product, SalesLine, SalesOrg

from .pipeline import run_import
from .sources import DataFrameSource
from .synthetic import generate
from .testing import frame, line


def issue_codes(batch):
    return {i.code: i for i in batch.issues.all()}


class ContractTests(TestCase):
    def test_missing_required_column_fails_without_loading(self):
        data = frame(line()).drop(columns=["خالص بدون مالیات"])
        batch = run_import(DataFrameSource(data))
        self.assertEqual(batch.status, "failed")
        self.assertIn("خالص بدون مالیات", batch.message)
        self.assertFalse(SalesLine.objects.exists())

    def test_extra_columns_are_ignored(self):
        data = frame(line())
        data["ستون اضافه"] = "x"
        self.assertEqual(run_import(DataFrameSource(data)).rows_loaded, 1)


class CleaningTests(TestCase):
    def test_arabic_spellings_collapse_into_one_value(self):
        run_import(DataFrameSource(frame(
            line(channel="نمايندگي", section="عامل"),
            line(channel="نمایندگی", section="عامل"),
        )))
        self.assertEqual(SalesOrg.objects.filter(channel="نمایندگی").count(), 1)

    def test_return_detected_from_arabic_doc_type(self):
        run_import(DataFrameSource(frame(line(doc_type="فاكتور برگشتي", qty=-1, gross=-100, additions=0,
                                              deductions=0, net=-100, net_ex_tax=-100))))
        self.assertTrue(SalesLine.objects.get().is_return)

    def test_alias_from_admin_is_applied(self):
        ValueAlias.objects.create(field="customer_name", raw_value="شرکت الف", canonical_value="شرکت الف (سهامی)")
        run_import(DataFrameSource(frame(line(customer_name="شرکت الف"))))
        self.assertEqual(Customer.objects.get().name, "شرکت الف (سهامی)")

    def test_rows_missing_required_values_are_rejected(self):
        batch = run_import(DataFrameSource(frame(line(), line(product_code=None), line(date="بی‌تاریخ"))))
        self.assertEqual(batch.rows_loaded, 1)
        self.assertEqual(batch.rows_rejected, 2)
        self.assertIn("bad_date", issue_codes(batch))

    def test_amount_and_sign_checks(self):
        batch = run_import(DataFrameSource(frame(line(net=5), line(doc_type="فاکتور برگشتی"))))
        codes = issue_codes(batch)
        self.assertEqual(codes["amount_mismatch"].count, 1)
        self.assertEqual(codes["sign_mismatch"].count, 1)

    def test_duplicate_line_ids_keep_the_last(self):
        batch = run_import(DataFrameSource(frame(line(line_id="X", qty=1), line(line_id="X", qty=2))))
        self.assertEqual(SalesLine.objects.get(line_id="X").qty, Decimal("2"))
        self.assertIn("duplicate_line", issue_codes(batch))


class UnitTests(TestCase):
    def test_roll_converted_with_line_factor(self):
        run_import(DataFrameSource(frame(line(uom="رول 5/32مترمربع", conv_factor=5.32, qty=10, qty2=53.2))))
        self.assertEqual(SalesLine.objects.get().qty_base, Decimal("53.2"))
        self.assertEqual(UnitOfMeasure.objects.get().name, "رول 5/32 مترمربع")

    def test_roll_without_factor_is_flagged_then_fixed_by_default_factor(self):
        batch = run_import(DataFrameSource(frame(line(line_id="R1", uom="رول", qty=3, qty2=3))))
        self.assertIn("uom_no_factor", issue_codes(batch))
        unit = UnitOfMeasure.objects.get(name="رول")
        self.assertTrue(unit.needs_review)
        unit.default_factor = 5
        unit.save()
        batch = run_import(DataFrameSource(frame(line(line_id="R1", uom="رول", qty=3, qty2=3))))
        self.assertNotIn("uom_no_factor", issue_codes(batch))
        self.assertEqual(SalesLine.objects.get().qty_base, Decimal("15"))


class LoadTests(TestCase):
    def test_reimport_replaces_instead_of_duplicating(self):
        data = frame(line(line_id="A"), line(line_id="B"))
        run_import(DataFrameSource(data))
        batch = run_import(DataFrameSource(data))
        self.assertEqual(SalesLine.objects.count(), 2)
        self.assertEqual(batch.rows_replaced, 2)

    def test_replace_range_removes_lines_deleted_at_the_source(self):
        run_import(DataFrameSource(frame(line(line_id="A", date="1404/05/01"), line(line_id="B", date="1404/05/03"),
                                         line(line_id="C", date="1404/06/01"))))
        run_import(DataFrameSource(frame(line(line_id="A", date="1404/05/01"), line(line_id="B2", date="1404/05/03"))),
                   mode="replace_range")
        self.assertEqual(set(SalesLine.objects.values_list("line_id", flat=True)), {"A", "B2", "C"})

    def test_services_are_classified_from_settings(self):
        run_import(DataFrameSource(frame(line(product_code="S1", level0="هزینه ها و خدمات"), line())))
        self.assertEqual(Product.objects.get(code="S1").kind, "service")
        self.assertEqual(Product.objects.get(code="P1").kind, "product")
        self.assertEqual(SiteSettings.load().service_level0_set(), {"هزینه ها و خدمات"})

    def test_synthetic_export_loads_and_reports_cost_coverage(self):
        data = generate(first_year=1404, end="1404/03/31", invoices_per_year=200, seed=1)
        batch = run_import(DataFrameSource(data))
        self.assertEqual(batch.rows_loaded, len(data))
        self.assertEqual(batch.rows_rejected, 0)
        codes = issue_codes(batch)
        self.assertEqual(codes["cost_coverage"].severity, "warning")
        self.assertTrue(SalesLine.objects.filter(is_return=True).exists())
        self.assertTrue(Product.objects.filter(kind="service").exists())
