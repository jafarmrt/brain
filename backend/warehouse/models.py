"""Star schema: one fact table of invoice lines and its dimensions.

The source has six overlapping sales-classification columns. Only the three
real levels are stored (organisation → channel → section); «حوزه فروش»,
«حوزه فروش اصلی» and «گروه فروش» are derived from them (see docs/data-contract.md).
"""

from django.db import models


class SalesOrg(models.Model):
    org = models.CharField("سازمان فروش (شعبه)", max_length=100)
    channel = models.CharField("کانال فروش", max_length=100)
    section = models.CharField("بخش فروش", max_length=100)
    target_unit = models.ForeignKey(
        "targets.TargetUnit", null=True, blank=True, on_delete=models.SET_NULL,
        related_name="sales_orgs", verbose_name="واحد هدف",
    )

    class Meta:
        verbose_name = "ساختار فروش"
        verbose_name_plural = "ساختار فروش"
        unique_together = [("org", "channel", "section")]
        ordering = ["org", "channel", "section"]

    def __str__(self):
        return f"{self.org} / {self.channel} / {self.section}"


class Product(models.Model):
    KIND_CHOICES = [("product", "کالا"), ("service", "خدمات")]

    code = models.CharField("کد کالا", max_length=60, unique=True)
    name = models.CharField("نام کالا", max_length=300)
    level0 = models.CharField("سطح صفر", max_length=150, blank=True)
    level1 = models.CharField("سطح یک", max_length=150, blank=True)
    level2 = models.CharField("سطح دو", max_length=150, blank=True)
    level3 = models.CharField("سطح سه", max_length=150, blank=True)
    level4 = models.CharField("سطح چهار", max_length=150, blank=True)
    level5 = models.CharField("سطح پنج", max_length=150, blank=True)
    uom = models.ForeignKey("core.UnitOfMeasure", null=True, blank=True, on_delete=models.SET_NULL, verbose_name="واحد سنجش")
    is_active = models.BooleanField("در سبد فعال (Continue)", default=True)
    kind = models.CharField("نوع", max_length=10, choices=KIND_CHOICES, default="product")
    target_group = models.ForeignKey(
        "targets.ProductGroup", null=True, blank=True, on_delete=models.SET_NULL,
        related_name="products", verbose_name="گروه کالای هدف",
    )

    class Meta:
        verbose_name = "کالا"
        verbose_name_plural = "کالاها"
        ordering = ["code"]

    def __str__(self):
        return self.name


class Customer(models.Model):
    code = models.CharField("کد تفصیلی", max_length=60, unique=True)
    name = models.CharField("نام مشتری", max_length=300)
    since_year = models.PositiveSmallIntegerField("سال معرفی", null=True, blank=True)
    city = models.CharField("شهر", max_length=100, blank=True)
    province = models.CharField("استان", max_length=100, blank=True)
    last_agent = models.CharField("آخرین واسط", max_length=150, blank=True)

    class Meta:
        verbose_name = "مشتری"
        verbose_name_plural = "مشتریان"
        ordering = ["name"]

    def __str__(self):
        return self.name


class Agent(models.Model):
    name = models.CharField("نام واسط فروش", max_length=150, unique=True)

    class Meta:
        verbose_name = "واسط فروش"
        verbose_name_plural = "واسط‌های فروش"
        ordering = ["name"]

    def __str__(self):
        return self.name


class SalesLine(models.Model):
    """One invoice line. Returns carry negative quantities and amounts."""

    line_id = models.CharField("شناسه یکتا", max_length=60, unique=True)
    invoice_no = models.CharField("شماره فاکتور", max_length=60, db_index=True)
    is_return = models.BooleanField("برگشتی", default=False)
    date = models.DateField("تاریخ (میلادی)", db_index=True)
    jyear = models.PositiveSmallIntegerField("سال")
    jmonth = models.PositiveSmallIntegerField("ماه")
    jday = models.PositiveSmallIntegerField("روز")

    product = models.ForeignKey(Product, on_delete=models.PROTECT, related_name="lines", verbose_name="کالا")
    customer = models.ForeignKey(Customer, on_delete=models.PROTECT, related_name="lines", verbose_name="مشتری")
    agent = models.ForeignKey(Agent, null=True, blank=True, on_delete=models.PROTECT, related_name="lines", verbose_name="واسط فروش")
    sales_org = models.ForeignKey(SalesOrg, on_delete=models.PROTECT, related_name="lines", verbose_name="ساختار فروش")
    city = models.CharField("شهر", max_length=100, blank=True)
    warehouse = models.CharField("انبار", max_length=150, blank=True)
    installer = models.CharField("نصاب", max_length=150, blank=True)

    qty = models.DecimalField("مقدار", max_digits=18, decimal_places=4)
    # What qty_base was computed from; kept so it can be recomputed when a
    # unit's default factor changes (the uploaded file itself is not kept).
    uom = models.ForeignKey("core.UnitOfMeasure", null=True, blank=True, on_delete=models.PROTECT, related_name="lines", verbose_name="واحد سنجش")
    conv_factor = models.FloatField("ضریب تبدیل", null=True, blank=True)
    qty2 = models.DecimalField("مقدار 2", max_digits=18, decimal_places=4, null=True, blank=True)
    qty_base = models.DecimalField("مقدار به واحد پایه", max_digits=18, decimal_places=4)
    unit_price = models.BigIntegerField("فی", null=True, blank=True)
    gross = models.BigIntegerField("ناخالص ریالی")
    additions = models.BigIntegerField("اضافات", default=0)
    deductions = models.BigIntegerField("کسورات", default=0)
    net = models.BigIntegerField("خالص ریالی")
    net_ex_tax = models.BigIntegerField("خالص بدون مالیات")
    unit_cost = models.FloatField("فی بهای تمام شده", null=True, blank=True)

    batch = models.ForeignKey("ingest.ImportBatch", null=True, blank=True, on_delete=models.SET_NULL, related_name="lines", verbose_name="دسته ورود")

    class Meta:
        verbose_name = "قلم فاکتور"
        verbose_name_plural = "اقلام فاکتور"
        indexes = [
            models.Index(fields=["jyear", "jmonth"]),
            models.Index(fields=["date", "sales_org"]),
        ]

    def __str__(self):
        return self.line_id
