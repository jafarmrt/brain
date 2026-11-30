"""JSON API used by the dashboard front end.

Every endpoint honours the user's branch access (core.AccessScope).
Common query parameters: year, month, from, to (Jalali, 1405/08/25),
kind (product | service | all), org, channel, section, target_unit,
product_group, level0..level3, agent, customer, city, product (comma lists).
"""

from django.db.models import Max, Min
from rest_framework.decorators import api_view
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response

from core import jalali
from core.models import SiteSettings, allowed_orgs
from ingest.models import ImportBatch
from targets.attainment import attainment
from targets.models import ProductGroup, Target, TargetUnit
from warehouse.models import SalesOrg

from . import definitions, query


def _params(request):
    return {key: request.query_params.get(key) for key in request.query_params}


def _metric_names(request, default):
    names = [n for n in (request.query_params.get("metrics") or default).split(",") if n]
    try:
        definitions.resolve(names)
    except KeyError as exc:
        raise ValidationError(str(exc.args[0]))
    return names


def _freshness():
    batch = ImportBatch.objects.filter(status__in=["success", "warning"]).order_by("-finished_at").first()
    return {
        "last_import": batch.finished_at.isoformat() if batch and batch.finished_at else None,
        "latest_data_date": query.latest_data_date().strftime("%Y/%m/%d"),
    }


@api_view(["GET"])
def me(request):
    user = request.user
    orgs = allowed_orgs(user)
    return Response({
        "username": user.get_username(),
        "name": user.get_full_name() or user.get_username(),
        "can_admin": user.is_staff,
        "orgs": None if orgs is None else sorted(orgs),
    })


@api_view(["GET"])
def metric_catalogue(request):
    return Response([
        {"name": m.name, "label": m.label, "label_en": m.label_en, "unit": m.unit,
         "description": m.description, "higher_is_better": m.higher_is_better}
        for m in definitions.METRICS
    ])


@api_view(["GET"])
def filter_options(request):
    orgs = allowed_orgs(request.user)
    sales_orgs = SalesOrg.objects.all()
    if orgs is not None:
        sales_orgs = sales_orgs.filter(org__in=orgs)
    lines = query.scoped_lines(request.user)
    span = lines.aggregate(first=Min("jyear"), last=Max("jyear"))
    return Response({
        "years": list(range(span["first"], span["last"] + 1)) if span["first"] else [],
        "months": [{"value": i + 1, "label": name} for i, name in enumerate(jalali.MONTH_NAMES)],
        "sales_orgs": [{"org": s.org, "channel": s.channel, "section": s.section} for s in sales_orgs],
        "target_units": [{"id": u.id, "name": u.name} for u in TargetUnit.objects.filter(is_active=True)],
        "product_groups": [{"id": g.id, "name": g.name} for g in ProductGroup.objects.filter(is_active=True)],
        "level0": sorted({v for v in lines.values_list("product__level0", flat=True).distinct() if v}),
        "freshness": _freshness(),
    })


@api_view(["GET"])
def kpis(request):
    names = _metric_names(request, "net_ex_tax,sales_ex_tax,returns_ex_tax,discount_pct,return_ratio,invoice_count,customer_count,qty_area")
    result = query.kpis(request.user, _params(request), names)
    coverage = query.compute(["cost_coverage_pct"], query.lines(request.user, _params(request), query.resolve_period(_params(request))))
    settings = SiteSettings.load()
    result["warnings"] = []
    if any(n in names for n in ("gross_margin", "margin_pct")):
        pct = coverage["cost_coverage_pct"]
        if pct is None or pct < settings.cost_coverage_warning_pct:
            result["warnings"].append({
                "code": "cost_coverage",
                "message": f"بهای تمام‌شده فقط برای {pct or 0:.0f}٪ مبلغ فروش ثبت شده؛ سود و حاشیه کامل نیست.",
            })
    result["freshness"] = _freshness()
    return Response(result)


@api_view(["GET"])
def breakdown(request):
    params = _params(request)
    by = [b for b in (params.get("by") or "channel").split(",") if b]
    names = _metric_names(request, "net_ex_tax")
    period = query.resolve_period(params)
    try:
        rows = query.compute(names, query.lines(request.user, params, period), group_by=by)
        previous = query.compute(names, query.lines(request.user, params, period.previous_year()), group_by=by)
    except KeyError as exc:
        raise ValidationError(str(exc.args[0]))
    total = query.compute(names, query.lines(request.user, params, period))
    previous_by_key = {tuple(r["key"].values()): r["values"] for r in previous}
    sort_metric = names[0]
    for row in rows:
        before = previous_by_key.get(tuple(row["key"].values()), {})
        row["label"] = query.row_label(row["key"])
        row["filter"] = query.row_filter(by, row["key"])
        row["previous"] = {n: before.get(n) for n in names}
        row["change_pct"] = {n: query.change_pct(row["values"][n], before.get(n)) for n in names}
        value, whole = row["values"][sort_metric], total[sort_metric]
        row["share_pct"] = value / whole * 100 if value is not None and whole else None
    rows.sort(key=lambda r: r["values"][sort_metric] or 0, reverse=True)
    limit = int(params.get("limit") or 0)
    return Response({
        "period": period.as_dict(), "previous_period": period.previous_year().as_dict(), "by": by,
        "metrics": names, "total": total, "count": len(rows), "rows": rows[:limit] if limit else rows,
    })


@api_view(["GET"])
def timeseries(request):
    params = _params(request)
    names = _metric_names(request, "net_ex_tax")
    years = [int(y) for y in (params.get("years") or "").split(",") if y]
    qs = query.apply_filters(query.scoped_lines(request.user), params)
    if years:
        qs = qs.filter(jyear__in=years)
    rows = query.compute(names, qs, group_by=["month"])
    return Response({"rows": [
        {"year": r["key"]["jyear"], "month": r["key"]["jmonth"], **r["values"]} for r in rows
    ]})


@api_view(["GET"])
def target_attainment(request):
    params = _params(request)
    latest = query.latest_data_date()
    year = int(params.get("year") or latest.year)
    month = int(params["month"]) if params.get("month") else None
    as_of = jalali.parse(params["as_of"]) if params.get("as_of") else latest
    dims_param = params.get("dims")
    if dims_param is None or dims_param == "all":
        dims = None
    elif dims_param in ("", "company"):
        dims = ()
    else:
        dims = tuple(d for d in dims_param.split(",") if d)
        unknown = set(dims) - set(Target.DIMENSIONS)
        if unknown:
            raise ValidationError("بعد ناشناخته: " + "، ".join(sorted(unknown)))
    return Response({
        "year": year, "month": month, "as_of": as_of.strftime("%Y/%m/%d"),
        "results": attainment(year, month=month, dims=dims, as_of=as_of, user=request.user),
        "freshness": _freshness(),
    })


@api_view(["GET"])
def data_quality(request):
    batch = ImportBatch.objects.order_by("-started_at").first()
    if batch is None:
        return Response({"batch": None, "issues": []})
    return Response({
        "batch": {
            "id": batch.id, "source": batch.get_source_display(), "status": batch.status,
            "status_label": batch.get_status_display(), "rows_read": batch.rows_read,
            "rows_loaded": batch.rows_loaded, "rows_rejected": batch.rows_rejected,
            "finished_at": batch.finished_at.isoformat() if batch.finished_at else None,
            "message": batch.message,
        },
        "issues": [
            {"severity": i.severity, "code": i.code, "message": i.message, "count": i.count, "samples": i.samples}
            for i in batch.issues.all()
        ],
    })
