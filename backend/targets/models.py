"""Sales targets and the admin-defined units and product groups they use.

Target units and product groups do not match the source hierarchy one to one
(a unit may be a whole branch, a channel, or one section of a channel), so the
organisation defines them here with matching rules. `targets.mapping` writes
the result onto the dimensions (`SalesOrg.target_unit`, `Product.target_group`).
"""

from django.core.exceptions import ValidationError
from django.db import models

from core.models import UnitOfMeasure
from core.normalize import normalize_text


class TargetUnit(models.Model):
    name = models.CharField("نام واحد هدف", max_length=100, unique=True)
    order = models.PositiveIntegerField("ترتیب", default=0, help_text="قاعده‌های واحد با ترتیب کمتر زودتر بررسی می‌شوند.")
    is_active = models.BooleanField("فعال", default=True)

    class Meta:
        verbose_name = "واحد هدف"
        verbose_name_plural = "واحدهای هدف"
        ordering = ["order", "name"]

    def __str__(self):
        return self.name


class TargetUnitRule(models.Model):
    unit = models.ForeignKey(TargetUnit, on_delete=models.CASCADE, related_name="rules", verbose_name="واحد هدف")
    org = models.CharField("سازمان فروش (شعبه)", max_length=100, blank=True, help_text="خالی یعنی همه.")
    channel = models.CharField("کانال فروش", max_length=100, blank=True, help_text="خالی یعنی همه.")
    section = models.CharField("بخش فروش", max_length=100, blank=True, help_text="خالی یعنی همه.")

    class Meta:
        verbose_name = "قاعده واحد هدف"
        verbose_name_plural = "قاعده‌های واحد هدف"

    def __str__(self):
        parts = [self.org or "همه شعبه‌ها", self.channel or "همه کانال‌ها", self.section or "همه بخش‌ها"]
        return " / ".join(parts)

    def save(self, *args, **kwargs):
        self.org = normalize_text(self.org) or ""
        self.channel = normalize_text(self.channel) or ""
        self.section = normalize_text(self.section) or ""
        super().save(*args, **kwargs)

    def matches(self, sales_org):
        return all(
            not wanted or wanted == actual
            for wanted, actual in (
                (self.org, sales_org.org),
                (self.channel, sales_org.channel),
                (self.section, sales_org.section),
            )
        )


class ProductGroup(models.Model):
    name = models.CharField("نام گروه کالای هدف", max_length=100, unique=True)
    order = models.PositiveIntegerField("ترتیب", default=0)
    unit_family = models.CharField(
        "خانواده واحد برای هدف مقداری", max_length=10,
        choices=UnitOfMeasure.FAMILY_CHOICES, default="area",
    )
    is_active = models.BooleanField("فعال", default=True)

    class Meta:
        verbose_name = "گروه کالای هدف"
        verbose_name_plural = "گروه‌های کالای هدف"
        ordering = ["order", "name"]

    def __str__(self):
        return self.name


class ProductGroupRule(models.Model):
    FIELD_CHOICES = [
        ("level0", "سطح صفر"),
        ("level1", "سطح یک"),
        ("level2", "سطح دو"),
        ("level3", "سطح سه"),
        ("level4", "سطح چهار"),
        ("level5", "سطح پنج"),
        ("code", "کد کالا"),
        ("name_contains", "نام کالا شامل"),
    ]

    group = models.ForeignKey(ProductGroup, on_delete=models.CASCADE, related_name="rules", verbose_name="گروه کالای هدف")
    field = models.CharField("ستون", max_length=20, choices=FIELD_CHOICES)
    value = models.CharField("مقدار", max_length=200)

    class Meta:
        verbose_name = "قاعده گروه کالا"
        verbose_name_plural = "قاعده‌های گروه کالا"

    def __str__(self):
        return f"{self.get_field_display()} = {self.value}"

    def save(self, *args, **kwargs):
        self.value = normalize_text(self.value) or ""
        super().save(*args, **kwargs)

    def matches(self, product):
        if self.field == "name_contains":
            return self.value in (product.name or "")
        return getattr(product, self.field) == self.value


class Target(models.Model):
    """A sales target for a year (month empty) or one month.

    Every dimension is optional: no dimension is the company target; any
    combination of unit, product group, branch and sales agent is allowed.
    """

    year = models.PositiveSmallIntegerField("سال")
    month = models.PositiveSmallIntegerField(
        "ماه", null=True, blank=True, choices=[(m, str(m)) for m in range(1, 13)],
        help_text="خالی یعنی هدف سالانه.",
    )
    target_unit = models.ForeignKey(TargetUnit, null=True, blank=True, on_delete=models.CASCADE, verbose_name="واحد هدف")
    product_group = models.ForeignKey(ProductGroup, null=True, blank=True, on_delete=models.CASCADE, verbose_name="گروه کالای هدف")
    org = models.CharField("سازمان فروش (شعبه)", max_length=100, blank=True)
    agent = models.ForeignKey("warehouse.Agent", null=True, blank=True, on_delete=models.CASCADE, verbose_name="واسط فروش")
    amount = models.BigIntegerField("هدف مبلغ (ریال)", null=True, blank=True)
    quantity = models.DecimalField(
        "هدف مقدار (واحد پایه)", max_digits=18, decimal_places=2, null=True, blank=True,
        help_text="به واحد پایه خانواده گروه کالا؛ بدون گروه کالا، به متر مربع.",
    )

    class Meta:
        verbose_name = "هدف فروش"
        verbose_name_plural = "اهداف فروش"
        ordering = ["year", "month", "target_unit", "product_group"]

    DIMENSIONS = ("target_unit", "product_group", "org", "agent")

    def __str__(self):
        period = f"{self.year}" + (f"/{self.month:02d}" if self.month else "")
        return f"{period} — {self.scope_label()}"

    def scope_label(self):
        parts = [str(getattr(self, d)) for d in self.DIMENSIONS if getattr(self, d)]
        return " / ".join(parts) or "کل شرکت"

    def dimension_key(self):
        """Names of the dimensions this target is set on, e.g. ('target_unit',)."""
        return tuple(d for d in self.DIMENSIONS if getattr(self, d + ("_id" if d != "org" else "")))

    def clean(self):
        self.org = normalize_text(self.org) or ""
        if self.amount is None and self.quantity is None:
            raise ValidationError("دست‌کم یکی از «هدف مبلغ» یا «هدف مقدار» را وارد کنید.")
        duplicates = Target.objects.filter(
            year=self.year, month=self.month, target_unit=self.target_unit,
            product_group=self.product_group, org=self.org, agent=self.agent,
        ).exclude(pk=self.pk)
        if duplicates.exists():
            raise ValidationError("برای همین دوره و همین ترکیب، هدف دیگری ثبت شده است.")
