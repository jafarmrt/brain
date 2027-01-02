from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models

from .access import default_pages, sees_everything
from .normalize import normalize_text


class SiteSettings(models.Model):
    """One row of organisation-wide settings, edited in the admin panel."""

    MEASURE_CHOICES = [
        ("net_ex_tax", "خالص بدون مالیات"),
        ("net", "خالص ریالی"),
        ("gross", "ناخالص ریالی"),
    ]

    service_level0_values = models.TextField(
        "مقادیر «سطح صفر» که خدمات حساب می‌شوند",
        default="هزینه ها و خدمات",
        help_text="هر مقدار در یک سطر. اقلامی که سطح صفرشان یکی از این‌هاست در گزارش‌ها جدا از فروش کالا می‌آیند.",
    )
    target_measure = models.CharField(
        "مبلغ مبنای هدف", max_length=20, choices=MEASURE_CHOICES, default="net_ex_tax",
        help_text="عملکرد ریالی با این مبلغ با هدف مقایسه می‌شود.",
    )
    reload_window_days = models.PositiveIntegerField(
        "بازه بازخوانی (روز)", default=45,
        help_text="در هر به‌روزرسانی از راهکاران، فاکتورهای این چند روز اخیر دوباره خوانده می‌شوند تا ویرایش‌ها و برگشتی‌ها جا نمانند.",
    )
    refresh_every_hours = models.PositiveIntegerField(
        "به‌روزرسانی خودکار هر چند ساعت", default=2,
        help_text="صفر یعنی فقط یک بار در شب.",
    )
    refresh_work_hours_start = models.PositiveSmallIntegerField("شروع ساعت کاری", default=8)
    refresh_work_hours_end = models.PositiveSmallIntegerField("پایان ساعت کاری", default=18)
    nightly_refresh_hour = models.PositiveSmallIntegerField("ساعت به‌روزرسانی و تطبیق شبانه", default=2)
    manual_refresh_min_minutes = models.PositiveIntegerField(
        "حداقل فاصله دو به‌روزرسانی دستی (دقیقه)", default=15
    )
    cost_coverage_warning_pct = models.PositiveSmallIntegerField(
        "حداقل پوشش بهای تمام‌شده (درصد)", default=80,
        help_text="اگر بهای تمام‌شده برای کمتر از این درصد اقلام ثبت شده باشد، سود و حاشیه با هشدار نمایش داده می‌شوند.",
    )
    replace_max_missing_pct = models.PositiveSmallIntegerField(
        "حداکثر حذف مجاز در «جایگزینی بازه» (درصد)", default=5,
        help_text="اگر بیش از این درصد از اقلام موجودِ بازه در فایل تازه نباشد، ورود داده متوقف می‌شود تا حذف را تأیید کنید.",
    )
    earliest_year = models.PositiveSmallIntegerField(
        "قدیمی‌ترین سال معتبر", default=1380,
        help_text="ردیف‌هایی که تاریخشان پیش از این سال است اشتباه حساب و کنار گذاشته می‌شوند.",
    )
    future_days_allowed = models.PositiveSmallIntegerField(
        "تاریخ آینده تا چند روز پذیرفته شود", default=0,
        help_text="صفر یعنی فاکتورِ دیرتر از امروز کنار گذاشته می‌شود.",
    )
    seasonality_history_years = models.PositiveSmallIntegerField(
        "سال‌های پایه الگوی فصلی", default=3,
        help_text="برای محاسبه «جایی که باید تا امروز می‌بودیم» از سهم ماه‌ها در این چند سال گذشته استفاده می‌شود.",
    )
    pace_warning_pct = models.PositiveSmallIntegerField(
        "مرز هشدار سرعت تحقق (درصد)", default=90,
        help_text="اگر عملکرد کمتر از این درصدِ «جایی که باید تا امروز می‌بودیم» باشد، واحد «عقب» نشان داده می‌شود.",
    )
    targets_include_services = models.BooleanField(
        "خدمات در عملکرد هدف حساب شود", default=False,
    )
    targets_only_in_units = models.BooleanField(
        "فقط فروش واحدهای هدف در عملکرد هدف حساب شود", default=True,
        help_text="فروشی که به هیچ واحد هدفی وصل نیست (مثلاً فروش مواد اولیه) در تحقق هدف شرکت، گروه کالا، "
                  "شعبه و واسط حساب نمی‌شود. تا وقتی هیچ واحد هدفی تعریف نشده باشد، این گزینه اثری ندارد.",
    )
    default_quantity_family = models.CharField(
        "خانواده واحد برای هدف مقداری بدون گروه کالا", max_length=10, default="area",
        choices=[
            ("area", "سطح (متر مربع)"), ("length", "طول (متر)"), ("count", "تعداد (عدد)"),
            ("weight", "وزن (کیلوگرم)"), ("volume", "حجم"), ("other", "سایر"),
        ],
    )
    full_reload_every_days = models.PositiveSmallIntegerField(
        "بازخوانی کامل از راهکاران هر چند روز", default=7,
        help_text="در به‌روزرسانی شبانه، هر چند روز یک بار همه سال‌ها از نو خوانده می‌شوند. صفر یعنی هیچ‌وقت؛ "
                  "تطبیق شبانه جمع‌ها در هر حال انجام می‌شود.",
    )

    customer_rhythm_years = models.PositiveSmallIntegerField(
        "سال‌های پایه ریتم خرید مشتری", default=3,
        help_text="فاصله معمول خرید هر مشتری از خریدهای همین چند سال اخیر حساب می‌شود.",
    )
    customer_overdue_factor = models.FloatField(
        "مرز دیرکرد مشتری (چند برابر فاصله معمول)", default=2, validators=[MinValueValidator(1)],
        help_text="مشتری‌ای که بیش از این چند برابرِ فاصله معمولِ خریدهایش خرید نکرده، «دیرکرده» نشان داده می‌شود.",
    )
    customer_overdue_min_days = models.PositiveSmallIntegerField(
        "حداقل روز بدون خرید برای دیرکرد", default=45,
        help_text="تا این تعداد روز پس از آخرین خرید، هیچ مشتری‌ای دیرکرده حساب نمی‌شود.",
    )
    customer_overdue_min_purchases = models.PositiveSmallIntegerField(
        "حداقل خرید برای شناختن ریتم مشتری", default=3, validators=[MinValueValidator(2)],
        help_text="مشتری‌ای که در کمتر از این تعداد روز خرید کرده، فاصله معمول ندارد و دیرکرده حساب نمی‌شود.",
    )
    customer_lost_days = models.PositiveSmallIntegerField(
        "مرز از دست رفتن مشتری (روز بدون خرید)", default=365, validators=[MinValueValidator(1)],
        help_text="مشتری‌ای که این تعداد روز خرید نکرده، از دست رفته حساب می‌شود.",
    )

    rfm_method = models.CharField(
        "روش امتیاز RFM", max_length=10, default="standard",
        choices=[
            ("standard", "استاندارد: تعداد فاکتور و جمع خرید"),
            ("report", "مثل گزارش Power BI: تعداد قلم و میانگین قیمت واحد"),
        ],
        help_text="روش Power BI همه سال‌ها را حساب می‌کند و در آن امتیاز پولی «خالص ریالی ÷ مقدار» است، نه جمع خرید مشتری.",
    )
    rfm_years = models.PositiveSmallIntegerField(
        "سال‌های پایه RFM", default=3, validators=[MinValueValidator(1)],
        help_text="در روش استاندارد فقط خریدهای این چند سال اخیر امتیاز می‌گیرند.",
    )
    receivable_old_days = models.PositiveSmallIntegerField(
        "مرز طلب قدیمی (روز)", default=90, validators=[MinValueValidator(1)],
        help_text="طلبی که عمر تخمینی‌اش از این بیشتر است «قدیمی» نشان داده می‌شود.",
    )
    stock_stale_days = models.PositiveSmallIntegerField(
        "مرز کالای کم‌گردش (روز بدون فروش)", default=90, validators=[MinValueValidator(1)],
        help_text="کالایی که در این چند روز فروش نداشته، کم‌گردش است؛ مگر اینکه در همین مدت به انبار رسیده باشد.",
    )
    stock_dead_days = models.PositiveSmallIntegerField(
        "مرز کالای راکد (روز بدون فروش)", default=365, validators=[MinValueValidator(1)],
        help_text="کالایی که این تعداد روز فروش نداشته، راکد است.",
    )

    class Meta:
        verbose_name = "تنظیمات"
        verbose_name_plural = "تنظیمات"

    def __str__(self):
        return "تنظیمات"

    def save(self, *args, **kwargs):
        self.pk = 1
        super().save(*args, **kwargs)

    @classmethod
    def load(cls):
        obj, _ = cls.objects.get_or_create(pk=1)
        return obj

    def service_level0_set(self):
        return {
            normalize_text(line)
            for line in self.service_level0_values.splitlines()
            if normalize_text(line)
        }


class ValueAlias(models.Model):
    """Maps a spelling seen in the source to the canonical value."""

    FIELD_CHOICES = [
        ("customer_name", "نام مشتری"),
        ("product_name", "نام کالا"),
        ("agent", "واسط فروش"),
        ("city", "شهر"),
        ("org", "سازمان فروش"),
        ("channel", "کانال فروش"),
        ("section", "بخش فروش"),
        ("uom", "واحد سنجش"),
        ("warehouse", "انبار"),
        ("installer", "نصاب"),
        ("level", "سطح‌های کالا"),
    ]

    field = models.CharField("ستون", max_length=30, choices=FIELD_CHOICES)
    raw_value = models.CharField("مقدار در داده", max_length=300)
    canonical_value = models.CharField("مقدار درست", max_length=300)

    class Meta:
        verbose_name = "معادل‌سازی مقدار"
        verbose_name_plural = "معادل‌سازی مقادیر"
        unique_together = [("field", "raw_value")]
        ordering = ["field", "raw_value"]

    def __str__(self):
        return f"{self.raw_value} ← {self.canonical_value}"

    def save(self, *args, **kwargs):
        self.raw_value = normalize_text(self.raw_value) or ""
        self.canonical_value = normalize_text(self.canonical_value) or ""
        super().save(*args, **kwargs)


class UnitOfMeasure(models.Model):
    """Unit of measure and the family it belongs to.

    Quantities are only added up inside one family. `مقدار 2` in the source is
    already in the base unit (e.g. rolls converted to square metres); a unit
    whose lines arrive without a conversion factor is flagged for review.
    """

    FAMILY_CHOICES = [
        ("area", "سطح (متر مربع)"),
        ("length", "طول (متر)"),
        ("count", "تعداد (عدد)"),
        ("weight", "وزن (کیلوگرم)"),
        ("volume", "حجم"),
        ("other", "سایر"),
    ]
    BASE_UNIT = {
        "area": "متر مربع",
        "length": "متر",
        "count": "عدد",
        "weight": "کیلوگرم",
        "volume": "گالن",
        "other": "واحد",
    }

    name = models.CharField("واحد سنجش", max_length=100, unique=True)
    family = models.CharField("خانواده", max_length=10, choices=FAMILY_CHOICES, default="other")
    default_factor = models.FloatField(
        "ضریب تبدیل پیش‌فرض", null=True, blank=True,
        help_text="برای واحدهایی مثل «رول» که در داده ضریب تبدیل ندارند: هر واحد چند واحد پایه است.",
    )
    needs_review = models.BooleanField("نیاز به بررسی", default=False)

    class Meta:
        verbose_name = "واحد سنجش"
        verbose_name_plural = "واحدهای سنجش"
        ordering = ["family", "name"]

    def __str__(self):
        return self.name

    @property
    def base_unit(self):
        return self.BASE_UNIT[self.family]

    @staticmethod
    def guess_family(name):
        text = (name or "").replace(" ", "")
        if "مترمربع" in text:
            return "area"
        if "مترطول" in text or text == "متر":
            return "length"
        if "کیلو" in text:
            return "weight"
        if "گالن" in text or "لیتر" in text:
            return "volume"
        if text in {"عدد", "حلقه", "بسته", "جفت", "دستگاه"}:
            return "count"
        if text.startswith("رول"):
            return "area"
        return "other"


class UserAccess(models.Model):
    """What one person sees. Superusers have no limits; `core.access` applies the rest."""

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="access", verbose_name="کاربر",
    )
    all_data = models.BooleanField(
        "همه داده‌ها", default=False,
        help_text="فروش و هدف همه شعبه‌ها و واحدها. وقتی روشن است، انتخاب شعبه و واحد در پایین اثری ندارد.",
    )
    units = models.ManyToManyField(
        "targets.TargetUnit", blank=True, related_name="people", verbose_name="واحدهای فروش",
        help_text="برای کسی که فقط بخشی از یک شعبه را باید ببیند، مثلاً مدیر یک واحد. به شعبه‌های بالا اضافه می‌شود.",
    )
    company_target = models.BooleanField(
        "هدف کل شرکت را ببیند", default=False,
        help_text="برای کسی که همه داده‌ها را نمی‌بیند. هدف کل شرکت همراه با فروش کل شرکت و درصد تحقق نشان داده می‌شود؛ "
                  "هدف شعبه‌ها، واحدها و گروه‌های کالای دیگر پنهان می‌ماند.",
    )
    pages = models.JSONField("صفحه‌ها", default=default_pages, blank=True)

    class Meta:
        verbose_name = "دسترسی در گزارش‌ها"
        verbose_name_plural = "دسترسی در گزارش‌ها"

    def __str__(self):
        return str(self.user)


class AccessScope(models.Model):
    """Row-level access: a sales organisation (branch) a user may see."""

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
        related_name="access_scopes", verbose_name="کاربر",
    )
    org = models.CharField("سازمان فروش (شعبه)", max_length=100)

    class Meta:
        verbose_name = "دسترسی شعبه"
        verbose_name_plural = "دسترسی‌های شعبه"
        unique_together = [("user", "org")]

    def __str__(self):
        return f"{self.user} — {self.org}"

    def save(self, *args, **kwargs):
        self.org = normalize_text(self.org) or ""
        super().save(*args, **kwargs)


def allowed_orgs(user):
    """None means everything; otherwise the whole branches a user may see.

    Someone may also be limited to a unit inside a branch, so do not filter
    sales by this: use `metrics.query.scoped_lines`.
    """
    if sees_everything(user):
        return None
    return set(user.access_scopes.values_list("org", flat=True))
