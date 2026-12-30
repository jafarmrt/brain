import { useMemo } from "react";
import { Link, useSearchParams } from "react-router-dom";

import type { AttainmentResponse, BreakdownResponse, CustomersResponse, DriversResponse, KpiResponse, SeriesRow, TargetResult } from "../api";
import { BarList } from "../components/BarList";
import { Card, Delta, Empty, ErrorBox, Loading, PageHead, Status, Tabs } from "../components/bits";
import { Bullet } from "../components/Bullet";
import { baseOption, Chart, usePalette } from "../components/Chart";
import { FilterBar } from "../components/FilterBar";
import { Icon } from "../components/Icon";
import { KpiTile } from "../components/KpiTile";
import { PageLink } from "../components/PageLink";
import { useApp } from "../context";
import { filterValueLabel, rememberLabel } from "../dimensions";
import { faDigits, faNumber, faRange, money, MONTHS, percent, pickMoneyScale, type MoneyScale } from "../format";
import { useApi, useFilters, useUrlOption } from "../hooks";
import { explainChange } from "../reasons";
import { amountText, derivedNote, detailSearch, outsideNote, TARGET_DIMS, type TargetDim } from "../targets";

const KPI_METRICS = ["net_ex_tax", "qty_area", "invoice_count", "customer_count", "discount_pct", "return_ratio"];
const SPLITS = [
  { value: "target_unit", label: "واحد فروش" },
  { value: "product_group", label: "گروه کالا" },
  { value: "channel", label: "کانال" },
];
const HEADLINE = {
  ahead: "جلوتر از برنامه‌ایم",
  close: "نزدیک برنامه‌ایم",
  behind: "از برنامه عقبیم",
  no_data: "هنوز برای مقایسه با برنامه زود است",
};

/** The same status once the period is over: a result, not a pace. */
const HEADLINE_ENDED = {
  ahead: "به هدف رسیدیم",
  close: "کمی پایین‌تر از هدف تمام شد",
  behind: "به هدف نرسیدیم",
  no_data: "برای این دوره فروشی ثبت نشده است",
};

function withoutPeriod(filters: Record<string, string>) {
  const { year: _year, month: _month, ...rest } = filters;
  return rest;
}

/** The target that covers exactly the filtered scope, if there is one. */
function useScopeTarget(filters: Record<string, string>) {
  const scope = withoutPeriod(filters);
  const keys = Object.keys(scope);
  const { can } = useApp();
  const comparable = can("targets") && keys.every((k) => (TARGET_DIMS as string[]).includes(k));
  const response = useApi<AttainmentResponse>(comparable ? "targets/attainment/" : null, {
    year: filters.year, month: filters.month, dims: keys.length ? keys.join(",") : "company",
  });
  const result = comparable
    ? response.data?.results.find((r) => r.amount && Object.keys(r.filter).length === keys.length && keys.every((k) => String(r.filter[k]) === scope[k]))
    : undefined;
  return { result, loading: comparable && response.loading, error: comparable ? response.error : null };
}

function Headline({ result, scopeName, period }: { result: TargetResult; scopeName: string; period: string }) {
  const block = result.amount!;
  const scale = pickMoneyScale([block.target]);
  const note = derivedNote(result);
  const outside = outsideNote(result);
  const ended = result.days_left === 0;
  const { search } = window.location;
  return (
    <Card className="headline">
      <div className="headline-top">
        <div>
          <h2>{(ended ? HEADLINE_ENDED : HEADLINE)[block.status]}</h2>
          <p className="muted">{percent(block.attainment_pct, 0)} هدف {period} {scopeName} محقق شده{note && ` (${note})`}</p>
        </div>
        <Link className="more" to={{ pathname: "/targets", search: new URLSearchParams([...new URLSearchParams(search)].filter(([k]) => k === "year" || k === "month")).toString() }}>
          همه هدف‌ها <Icon name="chevron" size={16} />
        </Link>
      </div>
      <Bullet block={block} expectedLabel={ended ? undefined : result.expected_share_pct}
        label={`تحقق ${percent(block.attainment_pct, 0)}؛ انتظار تا امروز ${percent(result.expected_share_pct, 0)}`} />
      <div className="facts">
        <div className="fact"><span>{ended ? "فروش دوره" : "فروش تا امروز"}</span><b>{amountText(block.actual, "amount", scale, "")}</b><Delta change={result.amount_vs_last_year_pct} words /></div>
        <div className="fact"><span>هدف {period}</span><b>{amountText(block.target, "amount", scale, "")}</b></div>
        {block.forecast !== null && !ended && (
          <div className="fact"><span>با همین روند می‌رسیم به</span><b>{percent(block.forecast_pct, 0)} هدف</b><small>{amountText(block.forecast, "amount", scale, "")}</small></div>
        )}
        {block.required_per_month !== null && result.month === null && !ended && (
          <div className="fact"><span>لازم در هر ماه باقی‌مانده</span><b>{amountText(block.required_per_month, "amount", scale, "")}</b></div>
        )}
      </div>
      {outside && <p className="muted small">{outside}</p>}
    </Card>
  );
}

const ATTENTION: { dim: TargetDim; label: string }[] = [
  { dim: "target_unit", label: "واحد فروش" },
  { dim: "product_group", label: "گروه کالا" },
  { dim: "agent", label: "واسط فروش" },
];

/** The furthest-behind unit, product group and agent: where to look first. The API sorts them. */
function Attention({ filters }: { filters: Record<string, string> }) {
  const period = { year: filters.year, month: filters.month };
  const units = useApi<AttainmentResponse>("targets/attainment/", { ...period, dims: "target_unit" });
  const groups = useApi<AttainmentResponse>("targets/attainment/", { ...period, dims: "product_group" });
  const agents = useApi<AttainmentResponse>("targets/attainment/", { ...period, dims: "agent" });
  const all = [units, groups, agents];
  const error = all.find((a) => a.error)?.error;
  const hasTargets = all.some((a) => a.data?.results.some((r) => r.amount));
  const worst = ATTENTION.flatMap(({ dim, label }, i) => {
    const result = all[i].data?.results.find((r) => r.amount && (r.amount.status === "behind" || r.amount.status === "close"));
    return result ? [{ dim, label, result }] : [];
  });
  const scale = pickMoneyScale(worst.map((w) => w.result.amount!.expected_to_date));
  return (
    <Card title="اول این‌ها را ببینید" unit="عقب‌مانده‌ترین در هر بخش، نسبت به برنامه تا امروز" className="attention">
      {error && <ErrorBox message={error} />}
      {all.some((a) => a.loading) ? <Loading height={180} /> : worst.length === 0 ? !error && (
        <Empty>{hasTargets ? "همه واحدها، گروه‌های کالا و واسط‌ها از برنامه جلوترند." : "برای این دوره هدفی به تفکیک واحد، گروه کالا یا واسط ثبت نشده است."}</Empty>
      ) : (
        <ul>
          {worst.map(({ dim, label, result }) => (
            <li key={dim}>
              <PageLink page="explore" to={{ pathname: "/explore", search: detailSearch(result, dim, cleanPeriod(period)) }}>
                <span className="attention-name"><small>{label}</small><strong>{result.label}</strong></span>
                <span className="attention-text">
                  <Status status={result.amount!.status} />
                  <small>{money(result.amount!.actual, scale)} از {money(result.amount!.expected_to_date, scale)} {scale.label} مورد انتظار</small>
                </span>
                <span className="attention-pace"><b>{percent(result.amount!.pace_pct, 0)}</b><small>برنامه</small></span>
                <Icon name="chevron" size={18} />
              </PageLink>
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}

function cleanPeriod(period: { year?: string; month?: string }): Record<string, string> {
  return Object.fromEntries(Object.entries(period).filter((e): e is [string, string] => !!e[1]));
}

function TrendChart({ year, filters, scale }: { year: number; filters: Record<string, string>; scale: MoneyScale }) {
  const palette = usePalette();
  const series = useApi<{ rows: SeriesRow[] }>("timeseries/", { ...withoutPeriod(filters), years: `${year - 1},${year}`, metrics: "net_ex_tax" });
  const option = useMemo(() => {
    const byYear = (y: number) => MONTHS.map((_, i) => series.data?.rows.find((r) => r.year === y && r.month === i + 1)?.net_ex_tax ?? null);
    const fmt = (v: number | null) => (v === null || v === undefined ? "—" : `${money(v, scale)} ${scale.label}`);
    return {
      ...baseOption(palette),
      tooltip: { ...(baseOption(palette).tooltip as object), valueFormatter: fmt },
      xAxis: {
        type: "category", data: MONTHS, inverse: true,
        axisLine: { lineStyle: { color: palette.line } }, axisTick: { show: false },
        axisLabel: { color: palette["text-secondary"] },
      },
      yAxis: {
        type: "value", position: "right", splitNumber: 4, splitLine: { lineStyle: { color: palette.grid } },
        axisLabel: { color: palette["text-secondary"], formatter: (v: number) => money(v, scale) },
      },
      series: [
        { name: faDigits(year - 1), type: "line", data: byYear(year - 1), symbol: "circle", symbolSize: 6,
          lineStyle: { width: 2, type: "dashed", color: palette["series-prev"] }, itemStyle: { color: palette["series-prev"] } },
        { name: faDigits(year), type: "line", data: byYear(year), symbol: "circle", symbolSize: 8, connectNulls: false,
          lineStyle: { width: 3, color: palette["series-1"] }, areaStyle: { color: palette["series-1"], opacity: 0.08 },
          itemStyle: { color: palette["series-1"], borderColor: palette["surface-1"], borderWidth: 2 } },
      ],
    };
  }, [series.data, palette, scale, year]);
  if (series.error) return <ErrorBox message={series.error} />;
  if (series.loading) return <Loading height={300} />;
  return <Chart option={option} height="fill" ariaLabel={`خالص بدون مالیات ماهانه، سال ${faDigits(year)} در مقایسه با ${faDigits(year - 1)}`} />;
}

/** Two questions that come after «are we on plan?»: why did sales change, and which customers went quiet. */
function Pointers({ filters, scale }: { filters: Record<string, string>; scale: MoneyScale }) {
  const { can } = useApp();
  const drivers = useApi<DriversResponse>(can("why") ? "drivers/" : null, { ...filters, limit: 1 });
  const customers = useApi<CustomersResponse>(can("customers") ? "customers/" : null, { ...filters, limit: 1 });
  const search = new URLSearchParams(filters).toString();
  const total = drivers.data?.total;
  const reason = total && (total.value !== 0 || total.previous !== 0) ? explainChange(total) : null;
  const overdue = customers.data?.statuses.find((s) => s.name === "overdue");
  if (!reason && !overdue?.count) return null;
  return (
    <div className="grid two pointers">
      {reason && (
        <Link className="card pointer" to={{ pathname: "/why", search }}>
          <Icon name="reason" size={26} /><span><strong>{reason.title}</strong><small>{reason.detail}</small></span><Icon name="chevron" size={18} />
        </Link>
      )}
      {!!overdue?.count && (
        <Link className="card pointer" to={{ pathname: "/customers", search }}>
          <Icon name="people" size={26} />
          <span><strong>{faNumber(overdue.count)} مشتری دیر کرده‌اند</strong><small>بیش از معمولِ خودشان خرید نکرده‌اند؛ خرید سالانه‌شان {money(overdue.amount, scale)} {scale.label} بود.</small></span>
          <Icon name="chevron" size={18} />
        </Link>
      )}
    </div>
  );
}

export function Overview() {
  const { me, metrics, options, can } = useApp();
  const { filters, update } = useFilters();
  const [search] = useSearchParams();
  const [split, setSplit] = useUrlOption("split", "target_unit");
  const kpis = useApi<KpiResponse>("kpis/", { ...filters, metrics: KPI_METRICS.join(",") });
  const breakdown = useApi<BreakdownResponse>("breakdown/", { ...filters, by: split, metrics: "net_ex_tax" });
  const target = useScopeTarget(filters);

  const net = kpis.data?.values.net_ex_tax;
  const scale = pickMoneyScale([net?.value, net?.previous]);
  const latestYear = options?.years.at(-1) ?? 0;
  const year = Number(filters.year ?? latestYear);
  const scope = withoutPeriod(filters);
  const scoped = Object.keys(scope).length > 0;
  const scopeName = scoped ? Object.entries(scope).map(([k, v]) => filterValueLabel(k, v, options)).join("، ") : "کل شرکت";
  const periodName = filters.month ? `${MONTHS[Number(filters.month) - 1]} ${faDigits(year)}` : `سال ${faDigits(year)}`;
  // The month in progress is not a full month; say so, or its last point reads as a drop.
  const [latestY, latestM, latestD] = (options?.freshness.latest_data_date ?? "").split("/").map(Number);
  const partial = year === latestY && latestM ? `${MONTHS[latestM - 1]} تا روز ${faDigits(latestD)} است` : null;

  return (
    <>
      <PageHead title="خلاصه فروش">
        {kpis.data && <>{faRange(kpis.data.period.from, kpis.data.period.to)}، در مقایسه با {faRange(kpis.data.previous_period.from, kpis.data.previous_period.to)}</>}
      </PageHead>
      <FilterBar />
      {kpis.error && <ErrorBox message={kpis.error} />}
      {kpis.data?.warnings.map((w) => <div key={w.code} className="notice warning"><Icon name="alert" /><span>{w.message}</span></div>)}
      {target.error && !kpis.error && <ErrorBox message={target.error} />}

      <div className="stack">
        {target.loading ? <Loading height={230} /> : can("targets") && (
          <div className={`grid ${target.result && !scoped ? "lead" : ""}`}>
            {target.result && <Headline result={target.result} scopeName={scopeName} period={periodName} />}
            {!scoped && <Attention filters={filters} />}
          </div>
        )}

        {me?.scope && !scoped && target.result && <p className="muted">هدف بالا برای کل شرکت است. عددهای پایین فقط {me.scope.join("، ")} را نشان می‌دهند.</p>}
        <div className="grid kpis">
          {KPI_METRICS.map((name) =>
            metrics[name] && kpis.data ? (
              <KpiTile key={name} metric={metrics[name]} value={kpis.data.values[name]} scale={scale} previousPeriod={kpis.data.previous_period} />
            ) : (
              !kpis.error && <Loading key={name} height={124} />
            ),
          )}
        </div>

        <Pointers filters={filters} scale={scale} />

        <div className="grid halves">
          <Card className="chart-card" title="روند ماهانه فروش" unit={`خالص بدون مالیات، ${scale.label}${partial ? `؛ ${partial}` : ""}`}
            actions={can("trend") && <Link className="more" to={{ pathname: "/trend", search: search.toString() }}>سال‌های بیشتر <Icon name="chevron" size={16} /></Link>}>
            <div className="legend" aria-hidden="true">
              <span><i className="ln" />{faDigits(year)}</span>
              <span><i className="ln prev" />{faDigits(year - 1)}</span>
            </div>
            {year > 0 && <TrendChart year={year} filters={filters} scale={scale} />}
          </Card>

          <Card title="فروش از کجا آمده؟" unit={`${scale.label}، سهم از کل و تغییر نسبت به پارسال`}>
            <Tabs value={split} onChange={setSplit} options={SPLITS} />
            {breakdown.error && <ErrorBox message={breakdown.error} />}
            {breakdown.loading || !metrics.net_ex_tax ? <Loading height={260} /> : breakdown.data && breakdown.data.rows.length > 0 ? (
              <BarList rows={breakdown.data.rows} metric={metrics.net_ex_tax} scale={scale}
                onSelect={(row) => {
                  if (!row.filter) return;
                  for (const [k, v] of Object.entries(row.filter)) rememberLabel(k, v, row.label);
                  // The chosen tab now has a single row, so move to a split that still says something.
                  const next = SPLITS.find((s) => !filters[s.value] && !(s.value in row.filter!));
                  update({ ...row.filter, split: next?.value });
                }} />
            ) : !breakdown.error && <Empty>برای این فیلترها فروشی ثبت نشده است.</Empty>}
            {can("explore") && breakdown.data && breakdown.data.rows.length > 0 && (
              <Link className="more" to={{ pathname: "/explore", search: new URLSearchParams({ ...filters, by: split }).toString() }}>
                جدول کامل ({faNumber(breakdown.data.count)} ردیف) <Icon name="chevron" size={16} />
              </Link>
            )}
          </Card>
        </div>
      </div>
    </>
  );
}
