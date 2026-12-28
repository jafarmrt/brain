import datetime
from decimal import Decimal

from django.contrib.auth.models import User
from django.contrib.messages import get_messages
from django.test import TestCase

from core import jalali
from core.models import AccessScope, SiteSettings, UnitOfMeasure, ValueAlias
from warehouse import recompute
from warehouse.models import Agent, Customer, Product, SalesLine, SalesOrg

from .pipeline import run_import
from .sources import DataFrameSource
from .synthetic import generate
from .testing import frame, line, refund, sale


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
                   mode="replace_range", confirm_delete=True)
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


def stored():
    return set(SalesLine.objects.values_list("line_id", flat=True))


class RejectedRowTests(TestCase):
    def test_unknown_document_types_are_not_counted_as_sales(self):
        batch = run_import(DataFrameSource(frame(
            line(line_id="ok"), line(line_id="blank", doc_type=None), refund(100, "1404/05/01", doc_type="برگشت از فروش"),
        )))
        self.assertEqual(stored(), {"ok"})
        self.assertEqual(batch.rows_rejected, 2)
        issue = issue_codes(batch)["unknown_doc_type"]
        self.assertEqual((issue.severity, issue.count, set(issue.samples)), ("error", 2, {"(خالی)", "برگشت از فروش"}))

    def test_impossible_dates_are_rejected(self):
        tomorrow = jalali.today().togregorian() + datetime.timedelta(days=2)
        future = jalali.parse(tomorrow).strftime("%Y/%m/%d")
        batch = run_import(DataFrameSource(frame(line(line_id="ok"), line(date="1450/01/01"), line(date="1304/05/10"),
                                                 line(date=future))))
        self.assertEqual(stored(), {"ok"})
        codes = issue_codes(batch)
        self.assertEqual(codes["date_out_of_range"].count, 3)
        self.assertNotIn("missing_date", codes)
        settings = SiteSettings.load()
        settings.future_days_allowed = 5
        settings.save()
        self.assertEqual(run_import(DataFrameSource(frame(line(date=future)))).rows_loaded, 1)

    def test_numbers_written_as_text_are_read(self):
        run_import(DataFrameSource(frame(line(qty="۱۰", gross="1,000", additions="۹۰", deductions="(100)", net="1,190",
                                              net_ex_tax="1٬100", unit_cost="1,234"))))
        row = SalesLine.objects.get()
        self.assertEqual((row.qty, row.gross, row.additions, row.deductions, row.net, row.net_ex_tax, row.unit_cost),
                         (10, 1000, 90, -100, 1190, 1100, 1234))

    def test_text_that_is_not_a_number_is_never_read_as_zero(self):
        batch = run_import(DataFrameSource(frame(line(line_id="ok"), line(line_id="d", deductions="ندارد"),
                                                 line(line_id="g", gross="؟"), line(line_id="c", unit_cost="نامشخص"))))
        self.assertEqual(stored(), {"ok", "c"})
        codes = issue_codes(batch)
        self.assertEqual({c: codes[c].severity for c in ("bad_number_deductions", "bad_number_gross", "bad_number_unit_cost")},
                         {"bad_number_deductions": "error", "bad_number_gross": "error", "bad_number_unit_cost": "warning"})
        self.assertNotIn("missing_gross", codes)
        self.assertEqual(batch.rows_rejected, 2)

    def test_blank_additions_and_deductions_mean_zero(self):
        batch = run_import(DataFrameSource(frame(line(additions=None, deductions=None, net=1000, net_ex_tax=1000))))
        self.assertEqual((batch.rows_loaded, SalesLine.objects.get().deductions), (1, 0))

    def test_values_that_would_distort_a_report_are_reported(self):
        batch = run_import(DataFrameSource(frame(
            line(), refund(100, "1404/05/01"),
            line(net_ex_tax=9000), line(qty=-10, qty2=-10), refund(100, "1404/05/01", qty=1, qty2=1),
            line(uom="رول 5/32 مترمربع", conv_factor=10.6, qty=10, qty2=53.2), line(level0=None), line(uom=None),
        )))
        codes = issue_codes(batch)
        self.assertEqual({c: codes[c].count for c in ("ex_tax_mismatch", "qty_sign_mismatch", "factor_mismatch",
                                                      "missing_level0", "missing_uom")},
                         {"ex_tax_mismatch": 1, "qty_sign_mismatch": 2, "factor_mismatch": 1, "missing_level0": 1,
                          "missing_uom": 1})
        self.assertEqual(batch.rows_loaded, 8)

    def test_additions_that_are_not_tax_stay_in_net_excluding_tax(self):
        batch = run_import(DataFrameSource(frame(
            line(gross=1000, deductions=0, additions=150, net=1150, net_ex_tax=1050),
            refund(1000, "1404/05/01", additions=-150, net=-1150, net_ex_tax=-1050),
        )))
        self.assertNotIn("ex_tax_mismatch", issue_codes(batch))


class ReplaceRangeSafetyTests(TestCase):
    """«جایگزینی بازه» must not delete sales that the file merely leaves out."""

    def setUp(self):
        self.lines = [line(line_id=f"T{i}", date=f"1404/05/{i + 1:02d}") for i in range(30)]
        self.isfahan = line(line_id="I", date="1404/05/15", org="اصفهان")
        run_import(DataFrameSource(frame(*self.lines, self.isfahan)))
        self.before = stored()

    def replace(self, *lines, **options):
        return run_import(DataFrameSource(frame(*lines)), mode="replace_range", **options)

    def assertBlocked(self, batch, text):
        self.assertEqual(batch.status, "failed")
        self.assertIn(text, batch.message)
        self.assertEqual((stored(), batch.rows_loaded, batch.rows_replaced), (self.before, 0, 0))

    def test_file_of_one_branch(self):
        self.assertBlocked(self.replace(*self.lines), "اصفهان")

    def test_too_many_missing_lines(self):
        batch = self.replace(self.lines[0], self.lines[-1], self.isfahan)
        self.assertBlocked(batch, "٪ اقلام موجود")
        self.assertEqual(issue_codes(batch)["lines_missing"].count, 28)

    def test_mistyped_old_year(self):
        self.assertBlocked(self.replace({**self.lines[0], "date": "1394/05/01"}, self.lines[-1], self.isfahan), "1394/05/01")

    def test_missing_line_while_the_file_has_bad_rows(self):
        bad = {**self.lines[3], "customer_code": None}
        self.assertBlocked(self.replace(*self.lines[:3], bad, *self.lines[4:], self.isfahan), "خطا داشت")

    def test_a_few_deleted_lines_need_no_confirmation(self):
        batch = self.replace(*self.lines[:5], *self.lines[6:], self.isfahan)
        self.assertEqual(stored(), self.before - {"T5"})
        self.assertEqual(issue_codes(batch)["lines_missing"].samples, ["T5"])

    def test_confirmed_deletion(self):
        batch = self.replace(self.lines[0], self.lines[-1], confirm_delete=True)
        self.assertEqual(stored(), {"T0", "T29"})
        self.assertEqual(batch.rows_replaced, 31)

    def test_line_moved_from_a_date_outside_the_range(self):
        run_import(DataFrameSource(frame(line(line_id="M", date="1404/08/01"))))
        batch = self.replace(*self.lines, self.isfahan, line(line_id="M", date="1404/05/20"))
        self.assertEqual(batch.rows_loaded, 32)
        self.assertEqual(SalesLine.objects.get(line_id="M").jmonth, 5)

    def test_upsert_reports_lines_the_file_does_not_have(self):
        batch = run_import(DataFrameSource(frame(*self.lines[:10], *self.lines[12:])))
        self.assertEqual(stored(), self.before)
        self.assertEqual(issue_codes(batch)["lines_not_in_file"].samples, ["T10", "T11"])


class StoredDataTests(TestCase):
    """Changes that reach the sales already in the warehouse."""

    def test_an_old_file_does_not_bring_back_old_names(self):
        run_import(DataFrameSource(frame(sale(1, "1404/05/01", customer_name="نام تازه", level2="گروه تازه"))))
        run_import(DataFrameSource(frame(sale(1, "1390/05/01", customer_name="نام قدیم", level2="گروه قدیم"))))
        self.assertEqual((Customer.objects.get().name, Product.objects.get().level2), ("نام تازه", "گروه تازه"))
        run_import(DataFrameSource(frame(sale(1, "1404/06/01", customer_name="نام تازه‌تر", level2="گروه تازه‌تر"))))
        self.assertEqual((Customer.objects.get().name, Product.objects.get().level2), ("نام تازه تر", "گروه تازه تر"))

    def test_service_list(self):
        run_import(DataFrameSource(frame(line(level0="ملزومات"), line(product_code="P2"))))
        settings = SiteSettings.load()
        settings.service_level0_values += "\nملزومات"
        settings.save()
        self.assertEqual(recompute.reclassify_services(), 1)
        self.assertEqual(Product.objects.get(code="P1").kind, "service")
        self.assertEqual(Product.objects.get(code="P2").kind, "product")

    def test_default_factor(self):
        run_import(DataFrameSource(frame(
            line(line_id="none", uom="رول", qty=3, qty2=3), line(line_id="own", uom="رول", qty=3, qty2=30, conv_factor=10),
            line(line_id="qty2", uom="رول", qty=3, qty2=12),
        )))
        unit = UnitOfMeasure.objects.get(name="رول")

        def base():
            return dict(SalesLine.objects.values_list("line_id", "qty_base"))

        for factor, expected in ((5, {"none": 15, "own": 30, "qty2": 15}), (None, {"none": 3, "own": 30, "qty2": 12})):
            unit.default_factor = factor
            unit.save()
            recompute.recompute_unit(unit)
            self.assertEqual(base(), expected)
            again = frame(line(line_id="x", uom="رول", qty=3, qty2=3))  # an import gives the same answer
            run_import(DataFrameSource(again))
            self.assertEqual(base()["x"], base()["none"])
            SalesLine.objects.filter(line_id="x").delete()

    def test_aliases(self):
        run_import(DataFrameSource(frame(
            line(line_id="1", agent="علی رضائی", org="طهران", city="طهران", customer_name="الف", uom="مترمربع"),
            line(line_id="2", agent="علی رضایی", org="تهران", city="تهران", customer_name="الف", uom="متر مربع"),
        )))
        for field, raw, canonical in (("agent", "علی رضائی", "علی رضایی"), ("org", "طهران", "تهران"),
                                      ("city", "طهران", "تهران"), ("customer_name", "الف", "ب"),
                                      ("uom", "مترمربع", "متر مربع")):
            recompute.apply_alias(ValueAlias.objects.create(field=field, raw_value=raw, canonical_value=canonical))
        self.assertEqual(list(Agent.objects.values_list("name", flat=True)), ["علی رضایی"])
        self.assertEqual(list(SalesOrg.objects.values_list("org", flat=True)), ["تهران"])
        self.assertEqual(set(SalesLine.objects.values_list("city", "agent__name", "sales_org__org", "uom__name")),
                         {("تهران", "علی رضایی", "تهران", "متر مربع")})
        self.assertEqual(Customer.objects.get().name, "ب")
        self.assertEqual(UnitOfMeasure.objects.count(), 1)

    def test_alias_that_only_renames(self):
        run_import(DataFrameSource(frame(line(agent="الف", channel="پروژه"))))
        for field, raw, canonical in (("agent", "الف", "ب"), ("channel", "پروژه", "پروژه ها")):
            recompute.apply_alias(ValueAlias(field=field, raw_value=raw, canonical_value=canonical))
        self.assertEqual(SalesLine.objects.get().agent.name, "ب")
        self.assertEqual(SalesOrg.objects.get().channel, "پروژه ها")

    def test_admin_changes_are_applied_to_stored_sales(self):
        run_import(DataFrameSource(frame(line(level0="ملزومات", uom="رول", qty=3, qty2=3, org="طهران"))))
        AccessScope.objects.create(user=User.objects.create_user("branch"), org="طهران")
        self.client.force_login(User.objects.create_superuser("admin", password="x"))
        page = "/admin/core/sitesettings/1/change/"
        data = {f.name: getattr(SiteSettings.load(), f.name) for f in SiteSettings._meta.fields if f.name != "id"}
        data["targets_include_services"] = ""
        data["service_level0_values"] = "ملزومات"
        self.assertRedirects(self.client.post(page, data), "/admin/core/sitesettings/", fetch_redirect_response=False)
        self.assertEqual(Product.objects.get().kind, "service")
        unit = UnitOfMeasure.objects.get()
        self.client.post(f"/admin/core/unitofmeasure/{unit.pk}/change/",
                         {"name": unit.name, "family": "area", "default_factor": 5})
        self.assertEqual(SalesLine.objects.get().qty_base, 15)
        response = self.client.post("/admin/core/valuealias/add/",
                                    {"field": "org", "raw_value": "طهران", "canonical_value": "تهران"})
        self.assertEqual(SalesOrg.objects.get().org, "تهران")
        self.assertIn("دسترسی‌های شعبه", " ".join(str(m) for m in get_messages(response.wsgi_request)))
