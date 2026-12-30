"""The data contract for sales lines.

The Excel export and the Rahkaran SQL view must both deliver these columns
(Persian headers as they appear in today's export). Every source is checked
against this list before anything is loaded; extra columns are ignored.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class Column:
    source: str  # header in the export / column in the SQL view
    field: str  # canonical name used in code
    kind: str  # text, code, number, int, date
    required: bool = True
    description: str = ""


SALES_COLUMNS = [
    Column("UniqueID", "line_id", "code", description="شناسه یکتای قلم فاکتور"),
    Column("نوع سند", "doc_type", "text", description="«فاکتور» یا «فاکتور برگشتی»"),
    Column("شماره سند سال", "invoice_no", "code", description="شماره فاکتور با پیشوند سال"),
    Column("تاریخ", "date", "date", description="تاریخ شمسی فاکتور، مثل 1405/08/25"),
    Column("کد کالا", "product_code", "code"),
    Column("نام کالا", "product_name", "text"),
    Column("سطح صفر", "level0", "text"),
    Column("سطح یک", "level1", "text", required=False),
    Column("سطح دو", "level2", "text", required=False),
    Column("سطح سه", "level3", "text", required=False),
    Column("سطح چهار", "level4", "text", required=False),
    Column("سطح پنج", "level5", "text", required=False),
    Column("ConType", "product_status", "text", required=False, description="Continue / Discontinue"),
    Column("واحد سنجش", "uom", "text"),
    Column("ضریب تبدیل", "conv_factor", "number", required=False),
    Column("مقدار", "qty", "number"),
    Column("مقدار 2", "qty2", "number", required=False, description="مقدار به واحد پایه (مثلاً رول ← متر مربع)"),
    Column("فی", "unit_price", "number", required=False),
    Column("ناخالص ریالی", "gross", "number"),
    Column("اضافات", "additions", "number"),
    Column("کسورات", "deductions", "number"),
    Column("خالص ریالی", "net", "number"),
    Column("خالص بدون مالیات", "net_ex_tax", "number"),
    Column("فی بهای تمام شده", "unit_cost", "number", required=False),
    Column("کد تفصیلی", "customer_code", "code"),
    Column("نام مشتری", "customer_name", "text"),
    Column("سال معرفی مشتری", "customer_since", "int", required=False),
    Column("شهر", "city", "text", required=False),
    Column("واسط فروش", "agent", "text", required=False),
    Column("آخرین واسط مشتری", "customer_last_agent", "text", required=False),
    Column("سازمان فروش", "org", "text"),
    Column("کانال فروش", "channel", "text"),
    Column("بخش فروش", "section", "text"),
    Column("گروه فروش", "sales_group", "text", required=False, description="در داده فعلی همیشه برابر «بخش فروش»؛ فقط برای کنترل"),
    Column("نام انبار", "warehouse", "text", required=False),
    Column("نام نصاب", "installer", "text", required=False),
]

# Balances and stock are the state on one day, not documents: each file
# replaces the one of the same day (ingest/snapshots.py).
RECEIVABLE_COLUMNS = [
    Column("تفصیل طرف مقابل", "code", "code", description="همان «کد تفصیلی» در فروش"),
    Column("عنوان طرف مقابل", "name", "text"),
    Column("مانده مطالبات", "balance", "number", description="بدهکار مثبت، بستانکار منفی"),
    Column("واسط فروش", "agent", "text", required=False),
]
STOCK_COLUMNS = [
    Column("کد کالا", "code", "code"),
    Column("نام کالا", "name", "text"),
    Column("مشخصات فنی", "spec", "text", required=False),
    Column("واحد سنجش", "uom", "text"),
    Column("موجودی روز", "qty", "number"),
    Column("موجودی سه ماه قبل", "qty_before", "number", required=False),
    Column("مبلغ موجودی روز", "value", "number", required=False),
    Column("تاریخ آخرین ورودی", "last_in", "date", required=False),
    Column("تاریخ آخرین فروش", "last_sale", "date", required=False,
           description="بدون فروشی که بعداً برگشته است"),
    Column("سطح صفر کالا", "level0", "text", required=False),
    Column("سطح یک کالا", "level1", "text", required=False),
    Column("سطح دو کالا", "level2", "text", required=False),
    Column("سطح سه کالا", "level3", "text", required=False),
    Column("سطح چهار کالا", "level4", "text", required=False),
]

REQUIRED_SOURCES = [c.source for c in SALES_COLUMNS if c.required]
BY_SOURCE = {c.source: c for c in SALES_COLUMNS}

BY_FIELD = {c.field: c for c in SALES_COLUMNS}

SALE_DOC_TYPES = {"فاکتور"}
RETURN_DOC_TYPES = {"فاکتور برگشتی"}


class ContractError(Exception):
    """The source does not deliver the columns the contract requires."""


def check_columns(columns):
    """Raise ContractError listing every missing required column."""
    from core.normalize import normalize_text

    present = {normalize_text(c) for c in columns}
    missing = [c for c in REQUIRED_SOURCES if normalize_text(c) not in present]
    if missing:
        raise ContractError("ستون‌های لازم در فایل نیست: " + "، ".join(missing))
