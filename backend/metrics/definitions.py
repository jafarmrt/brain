"""Every KPI is defined here and nowhere else.

Base metrics are database aggregates; derived metrics are computed from base
values. Each one carries the Persian label and the definition shown to users
when they click a number.
"""

from dataclasses import dataclass, field

from django.db.models import CharField, Count, F, FloatField, Q, Sum, Value
from django.db.models.functions import Abs, Concat

SALE = Q(is_return=False)
RETURN = Q(is_return=True)
# A zero unit cost means "not recorded yet", not "free".
COSTED = Q(unit_cost__isnull=False) & ~Q(unit_cost=0)

# The service centre numbers its invoices from 1 as well, so a number alone may
# stand for two invoices: one of goods and one of services.
INVOICE = Concat("product__kind", Value(" "), "invoice_no", output_field=CharField())

BASE_AGGREGATES = {
    "gross": Sum("gross"),
    "gross_sales": Sum("gross", filter=SALE),
    "additions": Sum("additions"),
    "deductions": Sum("deductions"),
    "deductions_sales": Sum("deductions", filter=SALE),
    "net": Sum("net"),
    "net_ex_tax": Sum("net_ex_tax"),
    "sales_ex_tax": Sum("net_ex_tax", filter=SALE),
    "returns_ex_tax": Sum("net_ex_tax", filter=RETURN),
    "invoice_count": Count(INVOICE, distinct=True, filter=SALE),
    "return_invoice_count": Count(INVOICE, distinct=True, filter=RETURN),
    "customer_count": Count("customer", distinct=True, filter=SALE),
    "product_count": Count("product", distinct=True, filter=SALE),
    "line_count": Count("id"),
    "qty_area": Sum("qty_base", filter=Q(uom__family="area")),
    "qty_length": Sum("qty_base", filter=Q(uom__family="length")),
    "qty_count": Sum("qty_base", filter=Q(uom__family="count")),
    "qty_weight": Sum("qty_base", filter=Q(uom__family="weight")),
    # The source stores unit cost negative on invoices and positive on returns.
    # Its size times the signed quantity adds cost for sales and takes it back
    # for returns, whichever sign convention the source uses.
    "cost": Sum(Abs(F("unit_cost")) * F("qty"), output_field=FloatField(), filter=COSTED),
    "net_ex_tax_costed": Sum("net_ex_tax", filter=COSTED),
}


def _ratio(numerator, denominator, scale=100):
    if not denominator or numerator is None:
        return None
    return float(numerator) / float(denominator) * scale


@dataclass(frozen=True)
class Metric:
    name: str
    label: str
    label_en: str
    unit: str  # rial, count, pct, m2, m, kg
    description: str
    needs: tuple = field(default_factory=tuple)
    compute: object = None  # callable(values) for derived metrics
    higher_is_better: bool = True

    @property
    def is_base(self):
        return self.compute is None


METRICS = [
    Metric("net_ex_tax", "خالص بدون مالیات", "Net sales excl. tax", "rial",
           "جمع «خالص بدون مالیات» فاکتورها منهای برگشتی‌ها.", ("net_ex_tax",)),
    Metric("net", "خالص ریالی", "Net sales", "rial",
           "ناخالص + اضافات − کسورات، منهای برگشتی‌ها.", ("net",)),
    Metric("gross", "ناخالص ریالی", "Gross sales", "rial",
           "مقدار × فی، منهای برگشتی‌ها.", ("gross",)),
    Metric("sales_ex_tax", "فروش بدون برگشتی", "Sales before returns", "rial",
           "خالص بدون مالیات فقط فاکتورهای فروش.", ("sales_ex_tax",)),
    Metric("returns_ex_tax", "مبلغ برگشتی", "Returns", "rial",
           "خالص بدون مالیات فاکتورهای برگشتی (عدد منفی).", ("returns_ex_tax",), higher_is_better=False),
    Metric("tax", "مالیات بر ارزش افزوده", "VAT", "rial",
           "خالص ریالی − خالص بدون مالیات.", ("net", "net_ex_tax"),
           lambda v: (v["net"] or 0) - (v["net_ex_tax"] or 0)),
    Metric("deductions", "تخفیف (کسورات)", "Discounts", "rial",
           "جمع کسورات، منهای برگشتی‌ها.", ("deductions",), higher_is_better=False),
    Metric("discount_pct", "درصد تخفیف", "Discount %", "pct",
           "کسورات فاکتورهای فروش ÷ ناخالص فاکتورهای فروش.", ("deductions_sales", "gross_sales"),
           lambda v: _ratio(v["deductions_sales"], v["gross_sales"]), higher_is_better=False),
    Metric("return_ratio", "نسبت برگشتی", "Return rate", "pct",
           "مبلغ برگشتی ÷ فروش بدون برگشتی.", ("returns_ex_tax", "sales_ex_tax"),
           lambda v: _ratio(-(v["returns_ex_tax"] or 0), v["sales_ex_tax"]), higher_is_better=False),
    Metric("invoice_count", "تعداد فاکتور", "Invoices", "count",
           "تعداد فاکتورهای فروش (بدون برگشتی).", ("invoice_count",)),
    Metric("return_invoice_count", "تعداد فاکتور برگشتی", "Return invoices", "count",
           "تعداد فاکتورهای برگشتی.", ("return_invoice_count",), higher_is_better=False),
    Metric("customer_count", "تعداد مشتری", "Customers", "count",
           "مشتریانی که در دوره دست‌کم یک فاکتور فروش داشته‌اند.", ("customer_count",)),
    Metric("product_count", "تعداد کالا", "Products sold", "count",
           "کالاهایی که در دوره فروش داشته‌اند.", ("product_count",)),
    Metric("avg_invoice", "میانگین مبلغ فاکتور", "Average invoice", "rial",
           "فروش بدون برگشتی ÷ تعداد فاکتور.", ("sales_ex_tax", "invoice_count"),
           lambda v: _ratio(v["sales_ex_tax"], v["invoice_count"], 1)),
    Metric("qty_area", "متراژ فروش", "Area sold", "m2",
           "مقدار به متر مربع، فقط کالاهای خانواده «سطح»، منهای برگشتی‌ها.", ("qty_area",)),
    Metric("qty_length", "طول فروش", "Length sold", "m",
           "مقدار به متر، فقط کالاهای خانواده «طول».", ("qty_length",)),
    Metric("qty_count", "تعداد فروش", "Units sold", "count",
           "مقدار، فقط کالاهای خانواده «تعداد».", ("qty_count",)),
    Metric("cost_coverage_pct", "پوشش بهای تمام‌شده", "Cost coverage", "pct",
           "سهم مبلغی از فروش که بهای تمام‌شده‌اش ثبت شده. سود و حاشیه فقط برای همین سهم معتبر است.",
           ("net_ex_tax_costed", "net_ex_tax"), lambda v: _ratio(v["net_ex_tax_costed"], v["net_ex_tax"])),
    Metric("gross_margin", "سود ناخالص (اقلام دارای بهای تمام‌شده)", "Gross margin (costed lines)", "rial",
           "خالص بدون مالیات − (فی بهای تمام‌شده × مقدار)، بهای برگشتی‌ها کم می‌شود؛ فقط اقلامی که بهای تمام‌شده دارند.",
           ("net_ex_tax_costed", "cost"),
           lambda v: None if v["net_ex_tax_costed"] is None else float(v["net_ex_tax_costed"]) - float(v["cost"] or 0)),
    Metric("margin_pct", "حاشیه سود ناخالص", "Gross margin %", "pct",
           "سود ناخالص ÷ خالص بدون مالیات، فقط اقلامی که بهای تمام‌شده دارند.",
           ("net_ex_tax_costed", "cost"),
           lambda v: _ratio(float(v["net_ex_tax_costed"] or 0) - float(v["cost"] or 0), v["net_ex_tax_costed"])),
]

BY_NAME = {m.name: m for m in METRICS}


def resolve(names):
    unknown = [n for n in names if n not in BY_NAME]
    if unknown:
        raise KeyError("شاخص ناشناخته: " + "، ".join(unknown))
    return [BY_NAME[n] for n in names]


PREFIX = "agg_"  # aliases must not clash with model field names


def aggregates_for(metrics):
    needed = {dep for m in metrics for dep in m.needs}
    return {PREFIX + name: BASE_AGGREGATES[name] for name in needed}


def finish(metrics, values):
    """Turn a dict of base aggregates into metric values."""
    values = {k[len(PREFIX):]: v for k, v in values.items() if k.startswith(PREFIX)}
    out = {}
    for metric in metrics:
        if metric.is_base:
            value = values.get(metric.needs[0])
        else:
            value = metric.compute(values)
        if value is not None and not isinstance(value, int):
            value = float(value)
        out[metric.name] = value
    return out


def values_without_sales(metrics):
    """Metric values of a scope with no invoice lines: sums are 0, ratios unknown."""
    unknown = {"cost", "net_ex_tax_costed"}
    zeros = {alias: None if alias[len(PREFIX):] in unknown else 0 for alias in aggregates_for(metrics)}
    return finish(metrics, zeros)


@dataclass(frozen=True)
class Term:
    """A named part of an analysis (not a metric), explained to users the same way."""

    name: str
    label: str
    description: str

    def as_dict(self):
        return {"name": self.name, "label": self.label, "description": self.description}


# Why sales changed. The effects of one comparison always add up to the change exactly.
# p and q are net price per base unit and quantity; 0 is last year, 1 is this year.
CHANGE_EFFECTS = [
    Term("quantity", "اثر مقدار",
         "اگر قیمت‌ها و سهم کالاها مثل پارسال می‌ماند، بیشتر یا کمتر فروختن چقدر فروش را تغییر می‌داد. "
         "برای هر خانواده واحد (متر مربع، متر و …) جدا حساب و سپس جمع می‌شود."),
    Term("mix", "اثر ترکیب کالا",
         "اثر جابه‌جا شدن فروش میان کالاهای گران‌تر و ارزان‌تر، با قیمت‌های پارسال."),
    Term("price", "اثر قیمت",
         "(میانگین قیمت امسال − میانگین قیمت پارسال) × مقدار امسال، برای کالاهایی که در هر دو دوره فروش داشته‌اند. "
         "قیمت پس از تخفیف و بدون مالیات است."),
    Term("new", "کالاهایی که پارسال فروش نداشتند",
         "فروش امسالِ کالاهایی که در دوره مشابه پارسال فروشی نداشتند. برایشان قیمت پارسال وجود ندارد."),
    Term("gone", "کالاهایی که امسال فروش ندارند",
         "فروش پارسالِ کالاهایی که در این دوره فروشی نداشته‌اند (با علامت منفی)."),
    Term("other", "برگشتی و اصلاحات",
         "کالاهایی که در یکی از دو دوره برگشتی‌شان از فروششان بیشتر بوده یا مقدار ندارند، پس قیمتشان قابل محاسبه نیست."),
]

# Where a customer stands. The limits are settings (SiteSettings, «مشتری»).
CUSTOMER_STATUSES = [
    Term("overdue", "دیرکرده", "بیش از حد معمولِ خودش خرید نکرده است؛ هنوز از دست نرفته و جای پیگیری دارد."),
    Term("lost", "تازه از دست رفته", "در همین دوره از مرز از دست رفتن گذشته است."),
    Term("new", "مشتری تازه", "نخستین خریدش در همین دوره بوده است."),
    Term("active", "فعال", "طبق ریتم معمول خودش خرید می‌کند، یا هنوز ریتم مشخصی ندارد."),
    Term("inactive", "غیرفعال", "پیش از این دوره از مرز از دست رفتن گذشته بود."),
]
