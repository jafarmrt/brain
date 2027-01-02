"""JSON API used by the dashboard front end.

Every endpoint honours what the user may see (core.access): the data and the pages.
Common query parameters: year, month, from, to (Jalali, 1405/08/25),
kind (product | service | all), org, channel, section, target_unit,
product_group, level0..level3, agent, customer, city, product (comma lists).
"""

from django.db.models import Max, Min
from django.http import StreamingHttpResponse
from rest_framework.decorators import api_view
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.response import Response

from core import jalali
from core.access import (
    NoAccess, needs_page, reach_of, sees_company_target, sees_everything, visible_pages, visible_sections,
)
from core.models import SiteSettings
from ingest.models import ImportBatch
from targets import board
from targets.attainment import attainment
from targets.models import ProductGroup, Target, TargetUnit
from warehouse.models import Agent, SalesOrg

from . import customers, definitions, drivers, query, receivables, rfm, stock, tables


KINDS = {"product", "service", "all"}


def _whole_number(params, key, label, low, high):
    if not params.get(key):
        return
    try:
        valid = low <= int(params[key]) <= high
    except ValueError:
        valid = False
    if not valid:
        raise ValidationError(f"«{label}» نامعتبر است: {params[key]}")


def _params(request):
    """Query parameters, checked: a bad address gets an explanation, not a server error."""
    params = {key: request.query_params.get(key) for key in request.query_params}
    _whole_number(params, "year", "سال", 1300, 1500)
    _whole_number(params, "month", "ماه", 1, 12)
    _whole_number(params, "limit", "تعداد ردیف", 0, 1_000_000)
    _whole_number(params, "page", "صفحه", 1, 1_000_000)
    for key, label in (("target_unit", "واحد هدف"), ("product_group", "گروه کالا")):
        if not all(v.strip().isdecimal() for v in (params.get(key) or "").split(",") if v):
            raise ValidationError(f"«{label}» نامعتبر است: {params[key]}")
    if params.get("kind") and params["kind"] not in KINDS:
        raise ValidationError(f"«نوع» نامعتبر است: {params['kind']}")
    dates = {}
    for key, label in (("from", "از تاریخ"), ("to", "تا تاریخ"), ("as_of", "تا امروز")):
        if params.get(key):
            try:
                dates[key] = jalali.parse(params[key])
            except ValueError:
                raise ValidationError(f"«{label}» نامعتبر است: {params[key]}")
    if ("from" in dates) != ("to" in dates):
        raise ValidationError("«از تاریخ» و «تا تاریخ» باید با هم بیایند.")
    if "from" in dates and dates["from"] > dates["to"]:
        raise ValidationError("«از تاریخ» بعد از «تا تاریخ» است.")
    return params


def _checked(function, *args, **kwargs):
    """Call an analysis; an unknown name in the address is the caller's mistake, not a server error."""
    try:
        return function(*args, **kwargs)
    except KeyError as exc:
        raise ValidationError(str(exc.args[0]))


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
    reach = reach_of(user)
    units = TargetUnit.objects.filter(id__in=reach.units) if reach else []
    return Response({
        "username": user.get_username(),
        "name": user.get_full_name() or user.get_username(),
        "can_admin": user.is_staff,
        # Branches and units this person is limited to; null: no limit.
        "scope": None if reach is None else [*sorted(reach.orgs), *(u.name for u in units)],
        "company_target": sees_company_target(user),
        "pages": visible_pages(user),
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
    sections = visible_sections(request.user)
    sales_orgs = SalesOrg.objects.all()
    units = TargetUnit.objects.filter(is_active=True)
    if sections is not None:
        sales_orgs = sections
        units = units.filter(sales_orgs__in=sections).distinct()
    lines = query.scoped_lines(request.user)
    span = lines.aggregate(first=Min("jyear"), last=Max("jyear"))
    return Response({
        "years": list(range(span["first"], span["last"] + 1)) if span["first"] else [],
        "months": [{"value": i + 1, "label": name} for i, name in enumerate(jalali.MONTH_NAMES)],
        "sales_orgs": [{"org": s.org, "channel": s.channel, "section": s.section} for s in sales_orgs],
        "target_units": [{"id": u.id, "name": u.name} for u in units],
        "product_groups": [{"id": g.id, "name": g.name} for g in ProductGroup.objects.filter(is_active=True)],
        "level0": sorted({v for v in lines.values_list("product__level0", flat=True).distinct() if v}),
        "freshness": _freshness(),
    })


@api_view(["GET"])
@needs_page("overview", "explore")
def kpis(request):
    names = _metric_names(request, "net_ex_tax,sales_ex_tax,returns_ex_tax,discount_pct,return_ratio,invoice_count,customer_count,qty_area")
    params = _params(request)
    result = query.kpis(request.user, params, names)
    coverage = query.compute(["cost_coverage_pct"], query.lines(request.user, params, query.resolve_period(params)))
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


# Splits that pages other than «تحلیل جزئیات» show; the rest open with that page only.
OVERVIEW_SPLITS = {"target_unit", "product_group", "channel"}


def _check_split(user, params, by):
    pages = visible_pages(user)
    allowed = (
        "explore" in pages
        or ("overview" in pages and set(by) <= OVERVIEW_SPLITS)
        or ("customers" in pages and by == ["product"] and params.get("customer"))  # what a customer buys
    )
    if not allowed:
        raise NoAccess


@api_view(["GET"])
@needs_page("explore", "overview", "customers")
def breakdown(request):
    params = _params(request)
    by = [b for b in (params.get("by") or "channel").split(",") if b]
    _check_split(request.user, params, by)
    names = _metric_names(request, "net_ex_tax")
    try:
        result = query.breakdown(request.user, params, names, by)
    except KeyError as exc:
        raise ValidationError(str(exc.args[0]))
    limit = int(params.get("limit") or 0)
    if limit:
        result["rows"] = result["rows"][:limit]
    return Response(result)


@api_view(["GET"])
@needs_page("trend", "overview")
def timeseries(request):
    params = _params(request)
    names = _metric_names(request, "net_ex_tax")
    try:
        years = [int(y) for y in (params.get("years") or "").split(",") if y]
    except ValueError:
        raise ValidationError(f"«سال‌ها» نامعتبر است: {params['years']}")
    qs = query.apply_filters(query.scoped_lines(request.user), params)
    if years:
        qs = qs.filter(jyear__in=years)
    rows = query.compute(names, qs, group_by=["month"])
    return Response({"rows": [
        {"year": r["key"]["jyear"], "month": r["key"]["jmonth"], **r["values"]} for r in rows
    ]})


@api_view(["GET"])
@needs_page("targets")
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


def _board_options(request, params):
    """The year, the day and the one unit, group, agent or branch a target table is narrowed to."""
    latest = query.latest_data_date()
    measure = params.get("measure") or "amount"
    if measure not in board.MEASURES:
        raise ValidationError(f"«مبلغ یا مقدار» نامعتبر است: {measure}")
    base = {}
    for name in Target.DIMENSIONS:
        value = params.get(name)
        if not value:
            continue
        if name == "agent":
            # An agent who has no sales in brain has no targets either: match nothing.
            value = Agent.objects.filter(name=value).values_list("id", flat=True).first() or -1
        elif name != "org":
            if not value.isdecimal():
                raise ValidationError("در صفحه هدف از هر فیلتر فقط یک مورد را می‌توان انتخاب کرد.")
            value = int(value)
        base[name] = value
    return int(params.get("year") or latest.year), {
        "measure": measure, "base": base, "user": request.user,
        "as_of": jalali.parse(params["as_of"]) if params.get("as_of") else latest,
    }


@api_view(["GET"])
@needs_page("targets")
def target_progress(request):
    """One scope month by month, added up, and beside the years before."""
    year, options = _board_options(request, _params(request))
    return Response(board.progress(year, **options))


@api_view(["GET"])
@needs_page("targets")
def target_grid(request):
    """Targets in two directions: agent × product group, unit → agent × month, …"""
    params = _params(request)
    year, options = _board_options(request, params)
    rows = [d for d in (params.get("by") or "target_unit").split(",") if d]
    month = int(params["month"]) if params.get("month") else None
    return Response(_checked(board.grid, year, rows, params.get("across") or "month", month=month,
                             cumulative=params.get("cumulative") in ("1", "true"), **options))


@api_view(["GET"])
@needs_page("targets")
def target_report(request):
    """Start of the year to a month, and that month alone, against target and last year."""
    params = _params(request)
    year, options = _board_options(request, params)
    month = int(params["month"]) if params.get("month") else None
    return Response(_checked(board.report, year, params.get("by") or "product_group", month=month, **options))


@api_view(["GET"])
@needs_page("quality")
def data_quality(request):
    # Not a refresh still in progress, nor the parts of a larger one.
    batch = (ImportBatch.objects.exclude(status__in=["pending", "running"]).exclude(job__in=["year", "repair"])
             .order_by("-started_at").first())
    if batch is None:
        return Response({"batch": None, "issues": []})
    # Samples and messages quote values of any branch, so only people who may
    # see every branch get them.
    unrestricted = sees_everything(request.user)
    return Response({
        "batch": {
            "id": batch.id, "source": batch.get_source_display(), "status": batch.status,
            "status_label": batch.get_status_display(), "rows_read": batch.rows_read,
            "rows_loaded": batch.rows_loaded, "rows_rejected": batch.rows_rejected,
            "finished_at": batch.finished_at.isoformat() if batch.finished_at else None,
            "message": batch.message if unrestricted else "",
        },
        "issues": [
            {"severity": i.severity, "code": i.code, "message": i.message, "count": i.count,
             "samples": i.samples if unrestricted else []}
            for i in batch.issues.all()
        ],
    })


LINES_PER_PAGE = 50


@api_view(["GET"])
@needs_page("why")
def sales_drivers(request):
    """Why sales changed: quantity, mix, price, products that came or went."""
    params = _params(request)
    result = _checked(drivers.explain, request.user, params, params.get("by") or "product_group",
                      params.get("compare") or "product")
    limit = int(params.get("limit") or 0)
    if limit:
        result["rows"] = result["rows"][:limit]
    return Response(result)


@api_view(["GET"])
@needs_page("why")
def sales_movers(request):
    """Who and what gained or lost the most, in rials."""
    params = _params(request)
    return Response(_checked(drivers.movers, request.user, params, params.get("by") or "customer",
                             int(params.get("limit") or 8)))


@api_view(["GET"])
@needs_page("customers")
def customer_overview(request):
    params = _params(request)
    result = _checked(customers.overview, request.user, params, params.get("status") or "overdue")
    limit = int(params.get("limit") or 0)
    if limit:
        result["rows"] = result["rows"][:limit]
    return Response(result)


@api_view(["GET"])
@needs_page("customers")
def customer_profile(request, code):
    result = customers.profile(request.user, _params(request), code)
    if result is None:
        raise NotFound("این مشتری پیدا نشد یا در محدوده دسترسی شما خریدی ندارد.")
    return Response(result)


@api_view(["GET"])
@needs_page("explore")
def sales_matrix(request):
    params = _params(request)
    metric = _metric_names(request, "net_ex_tax")[0]
    return Response(_checked(tables.matrix, request.user, params, metric, params.get("by") or "level2",
                             params.get("across") or "month_of_year"))


@api_view(["GET"])
@needs_page("explore")
def daily_sales(request):
    return Response(tables.daily(request.user, _params(request)))


@api_view(["GET"])
@needs_page("explore")
def invoice_lines(request):
    params = _params(request)
    return Response(tables.line_page(request.user, params, int(params.get("page") or 1), LINES_PER_PAGE))


@api_view(["GET"])
@needs_page("explore")
def invoice_lines_csv(request):
    response = StreamingHttpResponse(tables.export_csv(request.user, _params(request)), content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = 'attachment; filename="invoice-lines.csv"'
    return response


@api_view(["GET"])
@needs_page("rfm")
def customer_rfm(request):
    """Customers in segments by how recently, how often and how much they buy."""
    params = _params(request)
    return Response(_checked(rfm.overview, request.user, params, params.get("segment")))


@api_view(["GET"])
@needs_page("receivables")
def receivables_overview(request):
    """What customers owe on the latest day that was loaded."""
    params = _params(request)
    return Response(_checked(receivables.overview, request.user, params, params.get("side") or "debit"))


@api_view(["GET"])
@needs_page("inventory")
def stock_overview(request):
    """Stock on the latest day that was loaded, by how long it has not sold."""
    params = _params(request)
    return Response(_checked(stock.overview, request.user, params, params.get("status")))
