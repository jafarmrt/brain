from django.test import SimpleTestCase

from core import jalali
from core.models import UnitOfMeasure
from core.normalize import normalize_code, normalize_text


class NormalizeTests(SimpleTestCase):
    def test_arabic_letters_become_persian(self):
        self.assertEqual(normalize_text("نمايندگي"), "نمایندگی")
        self.assertEqual(normalize_text("فاكتور برگشتي"), "فاکتور برگشتی")

    def test_spacing_between_number_and_word(self):
        self.assertEqual(normalize_text("رول 5/20مترمربع"), normalize_text("رول 5/20 مترمربع"))

    def test_latin_codes_keep_their_digits_together(self):
        self.assertEqual(normalize_text("کد MU3006"), "کد MU3006")

    def test_whitespace_zwnj_and_blank(self):
        self.assertEqual(normalize_text("  هزینه  ها  "), "هزینه ها")
        self.assertEqual(normalize_text("می ‌ خواهم"), "می‌خواهم")
        self.assertIsNone(normalize_text("   "))
        self.assertIsNone(normalize_text(float("nan")))

    def test_codes(self):
        self.assertEqual(normalize_code(987650001.0), "987650001")
        self.assertEqual(normalize_code("۱۴۰۵/۰۸/۲۵"), "1405/08/25")
        self.assertEqual(normalize_code(" X9001 "), "X9001")


class JalaliTests(SimpleTestCase):
    def test_month_lengths(self):
        self.assertEqual(jalali.month_length(1405, 1), 31)
        self.assertEqual(jalali.month_length(1405, 8), 30)
        self.assertEqual(jalali.month_length(1403, 12), 30)  # leap year
        self.assertEqual(jalali.month_length(1405, 12), 29)

    def test_clamp_moves_30_esfand_in_common_year(self):
        self.assertEqual(jalali.clamp(1405, 12, 30).day, 29)

    def test_parse_formats(self):
        self.assertEqual(jalali.parse("1405/08/25").month, 8)
        self.assertEqual(jalali.parse("1405-8-5").day, 5)
        with self.assertRaises(ValueError):
            jalali.parse("25 Aban")

    def test_day_of_year(self):
        self.assertEqual(jalali.day_of_year(jalali.parse("1405/01/01")), 1)
        self.assertEqual(jalali.day_of_year(jalali.parse("1405/08/25")), 6 * 31 + 30 + 25)


class UnitFamilyTests(SimpleTestCase):
    def test_guess(self):
        self.assertEqual(UnitOfMeasure.guess_family("رول 10/60 مترمربع"), "area")
        self.assertEqual(UnitOfMeasure.guess_family("متر مربع"), "area")
        self.assertEqual(UnitOfMeasure.guess_family("مترطول"), "length")
        self.assertEqual(UnitOfMeasure.guess_family("کیلو گرم"), "weight")
        self.assertEqual(UnitOfMeasure.guess_family("گالن"), "volume")
        self.assertEqual(UnitOfMeasure.guess_family("حلقه"), "count")
        self.assertEqual(UnitOfMeasure.guess_family("رول"), "area")
