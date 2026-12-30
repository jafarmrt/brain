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

@dataclass(frozen=True)
class Segment(Term):
    """A group of customers with the same RFM pattern, and what to do about them."""

    action: str
    scores: tuple  # recency, frequency, monetary; e.g. "555"
    watch: bool = False  # worth a call before they are gone

    def as_dict(self):
        return {**super().as_dict(), "action": self.action}


# The widely used RFM segment table (all 125 scores), best customers first.
# The company's report uses the same table.
RFM_SEGMENTS = [
    Segment("champion", "قهرمان", "تازه، زیاد و پرمبلغ خرید می‌کند.", "رابطه را نگه دارید؛ کالای تازه را اول به او نشان دهید.",
            tuple("555 554 544 545 454 455 445".split())),
    Segment("loyal", "مشتری وفادار", "مرتب و پرمبلغ خرید می‌کند.", "کالای مکمل و گران‌تر پیشنهاد دهید.",
            tuple("543 444 435 355 354 345 344 335".split())),
    Segment("potential", "وفادار بالقوه", "به‌تازگی و بیش از یک بار خرید کرده است.", "با پیگیری منظم به خرید بعدی برسانید.",
            tuple("553 551 552 541 542 533 532 531 452 451 442 441 431 453 433 432 423 353 352 351 342 341 333 323".split())),
    Segment("new", "مشتری جدید", "به‌تازگی خرید کرده، ولی کم و کم‌مبلغ.", "تجربه خرید اول را پیگیری کنید.",
            tuple("512 511 422 421 412 411 311".split())),
    Segment("promising", "امیدوار کننده", "به‌تازگی خرید کرده، ولی هنوز کم‌تعداد.", "نیاز بعدی را بپرسید؛ بعضی خرید بزرگی داشته‌اند.",
            tuple("525 524 523 522 521 515 514 513 425 424 413 414 415 315 314 313".split())),
    Segment("attention", "نیاز به توجه", "بالاتر از متوسط خرید می‌کرد و کم‌کم دیر شده است.", "پیش از سرد شدن، پیشنهاد مشخصی بدهید.",
            tuple("535 534 443 434 343 334 325 324".split())),
    Segment("sleepy", "خواب آلود", "خرید کم داشته و مدتی است خبری نیست.", "یک یادآوری کم‌هزینه کافی است.",
            tuple("331 321 312 221 213".split())),
    Segment("at_risk", "در خطر", "زیاد یا پرمبلغ خرید می‌کرد، ولی مدتی است برنگشته است.", "تماس شخصی بگیرید و علت را بپرسید.",
            tuple("255 254 245 244 253 252 243 242 235 234 225 224 153 152 145 143 142 135 134 133 125 124".split()), watch=True),
    Segment("cant_lose", "از دست ندهید", "خریدهای پرمبلغی داشته و مدت‌هاست خرید نکرده است.", "مدیر فروش خودش تماس بگیرد.",
            tuple("155 154 144 214 215 115 114 113".split()), watch=True),
    Segment("hibernating", "خواب زمستانی", "خریدش کم و قدیمی است.", "فقط در پیشنهادهای عمومی بیاورید.",
            tuple("332 322 231 241 251 233 232 223 222 132 123 122 212 211".split())),
    Segment("lost", "از دست رفته", "خیلی وقت است خرید نکرده و کم خرید می‌کرد.", "وقت پیگیری شخصی نگذارید.",
            tuple("111 112 121 131 141 151".split())),
]

RFM_MEASURES = {
    "standard": [
        Term("recency", "تازگی", "تاریخ آخرین خرید."),
        Term("frequency", "تعداد فاکتور", "تعداد فاکتورهای فروش (بدون برگشتی)."),
        Term("monetary", "جمع خرید", "خالص بدون مالیات، منهای برگشتی‌ها."),
    ],
    "report": [
        Term("recency", "تازگی", "تاریخ آخرین سند، برگشتی هم حساب است."),
        Term("frequency", "تعداد قلم", "تعداد همه قلم‌های فاکتور، همراه با خدمات و برگشتی."),
        Term("monetary", "میانگین قیمت واحد", "خالص ریالی ÷ مقدار، با هر واحد سنجشی."),
    ],
}


@dataclass(frozen=True)
class AgeBucket(Term):
    days: int | None = None  # up to this age; None: no upper limit


# The age of a receivable is estimated (metrics/receivables.py).
RECEIVABLE_AGES = [
    AgeBucket("d30", "تا ۳۰ روز", "", 30),
    AgeBucket("d90", "۳۱ تا ۹۰ روز", "", 90),
    AgeBucket("d180", "۹۱ تا ۱۸۰ روز", "", 180),
    AgeBucket("d365", "۱۸۱ تا ۳۶۵ روز", "", 365),
    AgeBucket("older", "بیش از یک سال", ""),
]
UNKNOWN_AGE = AgeBucket("unknown", "نامشخص", "طلبی که از جمع فاکتورهای موجود این مشتری بیشتر است.")


@dataclass(frozen=True)
class StockStatus(Term):
    idle: bool = False  # money that is not working


# Where a product in stock stands. The limits are settings (SiteSettings, «مطالبات و موجودی»).
STOCK_STATUSES = [
    StockStatus("never", "بدون سابقه فروش", "هیچ تاریخ فروشی ندارد و تازه هم به انبار نرسیده است.", idle=True),
    StockStatus("dead", "راکد", "مدت زیادی است فروش نداشته است.", idle=True),
    StockStatus("slow", "کم‌گردش", "مدتی است فروش نداشته، ولی هنوز راکد نیست."),
    StockStatus("arrived", "تازه رسیده", "به‌تازگی به انبار رسیده و هنوز در این مدت فروش نداشته است."),
    StockStatus("moving", "در گردش", "به‌تازگی فروش داشته است."),
]

# Where a customer stands. The limits are settings (SiteSettings, «مشتری»).
CUSTOMER_STATUSES = [
    Term("overdue", "دیرکرده", "بیش از حد معمولِ خودش خرید نکرده است؛ هنوز از دست نرفته و جای پیگیری دارد."),
    Term("lost", "تازه از دست رفته", "در همین دوره از مرز از دست رفتن گذشته است."),
    Term("new", "مشتری تازه", "نخستین خریدش در همین دوره بوده است."),
    Term("active", "فعال", "طبق ریتم معمول خودش خرید می‌کند، یا هنوز ریتم مشخصی ندارد."),
    Term("inactive", "غیرفعال", "پیش از این دوره از مرز از دست رفتن گذشته بود."),
]
