"""The state of the Rahkaran connection, and the manual refresh."""

from rest_framework.decorators import api_view
from rest_framework.response import Response

from core.models import allowed_orgs

from . import rahkaran, sync
from .models import ImportBatch, MonthCheck


def _iso(moment):
    return moment.isoformat() if moment else None


def _reconciliation():
    checks = list(MonthCheck.objects.all())
    if not checks:
        return None
    return {
        "checked_at": _iso(checks[0].checked_at),
        "months": len(checks),
        "differing": [
            {"year": c.jyear, "month": c.jmonth, "status": c.status, "status_label": c.get_status_display(),
             "rows_diff": c.stored_rows - c.source_rows,
             "net_ex_tax_diff": round(c.stored_net_ex_tax - c.source_net_ex_tax)}
            for c in checks if c.status != "ok"
        ],
    }


def _state(user):
    active = sync.active()
    finished = ImportBatch.objects.filter(source="rahkaran", job__in=sync.JOBS, status__in=["success", "warning", "failed"])
    latest = finished.order_by("-finished_at").first()
    success = finished.exclude(status="failed").order_by("-finished_at").first()
    # Messages and company totals can tell a branch user about other branches.
    unrestricted = allowed_orgs(user) is None
    error = None
    if latest is not None and latest.status == "failed":
        error = latest.message if unrestricted else "آخرین به‌روزرسانی انجام نشد."
    reason = sync.why_not()
    return {
        "configured": rahkaran.configured(),
        "worker_alive": sync.worker_alive(),
        "running": {"status": active.status, "since": _iso(active.started_at)} if active else None,
        "last_success": _iso(success.finished_at) if success else None,
        "last_error": error,
        "can_refresh": not reason,
        "reason": reason,
        "next_allowed_at": _iso(sync.next_manual_refresh()),
        "reconciliation": _reconciliation() if unrestricted else None,
    }


@api_view(["GET", "POST"])
def sync_state(request):
    if request.method == "GET":
        return Response(_state(request.user))
    try:
        sync.request("window", user=request.user)
    except sync.NotNow as exc:
        return Response({"detail": str(exc)}, status=409)
    return Response(_state(request.user), status=202)
