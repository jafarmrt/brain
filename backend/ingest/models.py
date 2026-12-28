from django.conf import settings
from django.db import models


class ImportBatch(models.Model):
    SOURCE_CHOICES = [("excel", "فایل اکسل"), ("rahkaran", "راهکاران"), ("synthetic", "داده ساختگی")]
    JOB_CHOICES = [
        ("upload", "بارگذاری فایل"),
        ("window", "به‌روزرسانی روزهای اخیر"),
        ("nightly", "به‌روزرسانی و تطبیق شبانه"),
        ("full", "بازخوانی کامل"),
        ("year", "بازخوانی کامل، یک سال"),
        ("repair", "بازخوانی ماه ناهمخوان"),
    ]
    MODE_CHOICES = [
        ("upsert", "افزودن و جایگزینی اقلام هم‌شناسه"),
        ("replace_range", "جایگزینی کامل بازه تاریخ"),
    ]
    STATUS_CHOICES = [
        ("pending", "در صف"), ("running", "در حال اجرا"),
        ("success", "موفق"), ("warning", "موفق با هشدار"), ("failed", "ناموفق"),
    ]

    source = models.CharField("منبع", max_length=20, choices=SOURCE_CHOICES, default="excel")
    mode = models.CharField("روش", max_length=20, choices=MODE_CHOICES, default="upsert")
    job = models.CharField("کار", max_length=10, choices=JOB_CHOICES, default="upload")
    confirm_delete = models.BooleanField("حذف تأیید شده", default=False)
    file_name = models.CharField("نام فایل", max_length=255, blank=True)
    status = models.CharField("وضعیت", max_length=10, choices=STATUS_CHOICES, default="pending")
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, verbose_name="کاربر")
    started_at = models.DateTimeField("شروع", auto_now_add=True)
    finished_at = models.DateTimeField("پایان", null=True, blank=True)
    rows_read = models.PositiveIntegerField("ردیف خوانده‌شده", default=0)
    rows_loaded = models.PositiveIntegerField("ردیف بارگذاری‌شده", default=0)
    rows_rejected = models.PositiveIntegerField("ردیف ردشده", default=0)
    rows_replaced = models.PositiveIntegerField("ردیف قبلی جایگزین‌شده", default=0)
    date_from = models.DateField("از تاریخ", null=True, blank=True)
    date_to = models.DateField("تا تاریخ", null=True, blank=True)
    message = models.TextField("پیام", blank=True)

    class Meta:
        verbose_name = "ورود داده"
        verbose_name_plural = "ورود داده"
        ordering = ["-started_at"]

    def __str__(self):
        return f"{self.get_source_display()} — {self.file_name or self.started_at:%Y-%m-%d %H:%M}"


class DataQualityIssue(models.Model):
    SEVERITY_CHOICES = [("error", "خطا"), ("warning", "هشدار"), ("info", "اطلاع")]

    batch = models.ForeignKey(ImportBatch, on_delete=models.CASCADE, related_name="issues", verbose_name="ورود داده")
    severity = models.CharField("شدت", max_length=10, choices=SEVERITY_CHOICES)
    code = models.CharField("کد", max_length=50)
    message = models.TextField("شرح")
    count = models.PositiveIntegerField("تعداد", default=0)
    samples = models.JSONField("نمونه‌ها", default=list, blank=True)

    class Meta:
        verbose_name = "مورد کیفیت داده"
        verbose_name_plural = "کیفیت داده"
        ordering = ["batch", "severity", "code"]

    def __str__(self):
        return f"{self.get_severity_display()}: {self.message}"


class MonthCheck(models.Model):
    """The last comparison of one Jalali month's totals with Rahkaran."""

    STATUS_CHOICES = [
        ("ok", "برابر"),
        ("differs", "ناهمخوان"),
        ("rejected", "ناهمخوان به‌خاطر ردیف‌های ردشده یا تکراری"),
        ("not_in_source", "در راهکاران نیست"),
    ]

    jyear = models.PositiveSmallIntegerField("سال")
    jmonth = models.PositiveSmallIntegerField("ماه")
    status = models.CharField("وضعیت", max_length=15, choices=STATUS_CHOICES)
    checked_at = models.DateTimeField("زمان تطبیق")
    source_rows = models.PositiveIntegerField("ردیف در راهکاران", default=0)
    stored_rows = models.PositiveIntegerField("ردیف در سامانه", default=0)
    source_qty = models.FloatField("مقدار در راهکاران", default=0)
    stored_qty = models.FloatField("مقدار در سامانه", default=0)
    source_net = models.FloatField("خالص در راهکاران", default=0)
    stored_net = models.FloatField("خالص در سامانه", default=0)
    source_net_ex_tax = models.FloatField("خالص بدون مالیات در راهکاران", default=0)
    stored_net_ex_tax = models.FloatField("خالص بدون مالیات در سامانه", default=0)
    source_cost_rows = models.PositiveIntegerField("ردیف دارای بها در راهکاران", default=0)
    stored_cost_rows = models.PositiveIntegerField("ردیف دارای بها در سامانه", default=0)

    class Meta:
        verbose_name = "تطبیق ماه با راهکاران"
        verbose_name_plural = "تطبیق ماه‌ها با راهکاران"
        unique_together = [("jyear", "jmonth")]
        ordering = ["-jyear", "-jmonth"]

    def __str__(self):
        return f"{self.jyear}/{self.jmonth:02d}"


class SchedulerState(models.Model):
    """One row: when the scheduler was last seen running."""

    seen_at = models.DateTimeField(null=True, blank=True)

    @classmethod
    def load(cls):
        return cls.objects.get_or_create(pk=1)[0]
