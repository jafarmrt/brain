import uuid
from pathlib import Path

from django import forms
from django.conf import settings
from django.contrib import admin, messages
from django.core.exceptions import PermissionDenied
from django.shortcuts import redirect
from django.template.response import TemplateResponse
from django.urls import path, reverse

from . import rahkaran, sync
from .models import DataQualityIssue, ImportBatch, MonthCheck
from .pipeline import run_import
from .sources import ExcelSource


class UploadForm(forms.Form):
    file = forms.FileField(label="فایل اکسل فروش (.xlsx)")
    mode = forms.ChoiceField(label="روش", choices=ImportBatch.MODE_CHOICES, initial="upsert",
                             help_text="«جایگزینی کامل بازه» همه اقلام بین اولین و آخرین تاریخ فایل را پاک و از نو بارگذاری می‌کند.")

    confirm_delete = forms.BooleanField(
        label="حذف را تأیید می‌کنم", required=False,
        help_text="فقط برای «جایگزینی کامل بازه» و فقط وقتی لازم است که برنامه پیش از حذف زیاد متوقف شده باشد.",
    )

    def clean_file(self):
        upload = self.cleaned_data["file"]
        if not upload.name.lower().endswith(".xlsx"):
            raise forms.ValidationError("فقط فایل .xlsx پذیرفته می‌شود.")
        return upload


class RefreshForm(forms.Form):
    job = forms.ChoiceField(
        label="کار", initial="window",
        choices=[(value, label) for value, label in ImportBatch.JOB_CHOICES if value in sync.JOBS],
        help_text="بار اول «بازخوانی کامل» را اجرا کنید. به‌روزرسانی خودکار بعد از موفق شدن آن شروع می‌شود.",
    )
    confirm_delete = forms.BooleanField(
        label="حذف را تأیید می‌کنم", required=False,
        help_text="فقط وقتی لازم است که برنامه پیش از حذف زیاد متوقف شده باشد و بدانید این اقلام واقعاً در راهکاران نیستند.",
    )


class IssueInline(admin.TabularInline):
    model = DataQualityIssue
    extra = 0
    can_delete = False
    fields = ["severity", "message", "count", "samples"]
    readonly_fields = fields

    def has_add_permission(self, request, obj=None):
        return False


@admin.register(ImportBatch)
class ImportBatchAdmin(admin.ModelAdmin):
    list_display = ["started_at", "source", "job", "file_name", "status", "rows_read", "rows_loaded", "rows_rejected", "created_by"]
    list_filter = ["status", "source", "job"]
    readonly_fields = [f.name for f in ImportBatch._meta.fields]
    inlines = [IssueInline]

    def has_change_permission(self, request, obj=None):
        return False

    def get_urls(self):
        refresh = path("rahkaran/", self.admin_site.admin_view(self.refresh_view), name="ingest_importbatch_rahkaran")
        return [refresh, *super().get_urls()]

    def refresh_view(self, request):
        """Queue a refresh from Rahkaran; the scheduler process runs it."""
        if not self.has_add_permission(request):
            raise PermissionDenied
        form = RefreshForm(request.POST or None)
        changelist = reverse("admin:ingest_importbatch_changelist")
        if request.method == "POST" and rahkaran.configured() and form.is_valid():
            running = sync.active()
            if running is not None:
                messages.warning(request, "به‌روزرسانی دیگری در صف یا در حال اجراست؛ درخواست شما ثبت نشد.")
            else:
                sync.request(form.cleaned_data["job"], user=request.user,
                             confirm_delete=form.cleaned_data["confirm_delete"], limited=False)
                messages.success(request, "درخواست ثبت شد. نتیجه در همین فهرست دیده می‌شود.")
            return redirect(changelist)
        return TemplateResponse(request, "admin/ingest/rahkaran.html", {
            **self.admin_site.each_context(request),
            "title": "به‌روزرسانی از راهکاران",
            "form": form,
            "opts": self.model._meta,
            "configured": rahkaran.configured(),
            "worker_alive": sync.worker_alive(),
        })

    def add_view(self, request, form_url="", extra_context=None):
        if not self.has_add_permission(request):
            raise PermissionDenied
        form = UploadForm(request.POST or None, request.FILES or None)
        if request.method == "POST" and form.is_valid():
            upload = form.cleaned_data["file"]
            folder = Path(settings.PRIVATE_DATA_ROOT) / "uploads"
            folder.mkdir(parents=True, exist_ok=True)
            saved = folder / f"{uuid.uuid4().hex}.xlsx"
            with saved.open("wb") as out:
                for chunk in upload.chunks():
                    out.write(chunk)
            try:
                batch = run_import(ExcelSource(saved), mode=form.cleaned_data["mode"],
                                   user=request.user, file_name=upload.name,
                                   confirm_delete=form.cleaned_data["confirm_delete"])
            finally:
                saved.unlink(missing_ok=True)  # the source file is not kept
            level = {"success": messages.SUCCESS, "warning": messages.WARNING}.get(batch.status, messages.ERROR)
            messages.add_message(request, level, f"{batch.get_status_display()}: {batch.message}")
            return redirect(reverse("admin:ingest_importbatch_change", args=[batch.pk]))
        context = {
            **self.admin_site.each_context(request),
            "title": "ورود داده فروش از فایل اکسل",
            "form": form,
            "opts": self.model._meta,
        }
        return TemplateResponse(request, "admin/ingest/upload.html", context)


@admin.register(MonthCheck)
class MonthCheckAdmin(admin.ModelAdmin):
    list_display = ["__str__", "status", "source_rows", "stored_rows", "source_net_ex_tax", "stored_net_ex_tax",
                    "source_cost_rows", "stored_cost_rows", "checked_at"]
    list_filter = ["status", "jyear"]
    readonly_fields = [f.name for f in MonthCheck._meta.fields]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
