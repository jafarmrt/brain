import { useMemo } from "react";
import { Link, useSearchParams } from "react-router-dom";

import type { BreakdownResponse, KpiResponse, SeriesRow } from "../api";
import { BarList } from "../components/BarList";
import { Card, Empty, ErrorBox, Loading } from "../components/bits";
import { baseOption, Chart, usePalette } from "../components/Chart";
import { FilterBar } from "../components/FilterBar";
import { KpiTile } from "../components/KpiTile";
import { useApp } from "../context";
import { faDigits, money, MONTHS, pickMoneyScale, type MoneyScale } from "../format";
import { useApi, useFilters } from "../hooks";

const KPI_METRICS = ["net_ex_tax", "qty_area", "invoice_count", "customer_count", "discount_pct", "return_ratio"];

function withoutPeriod(filters: Record<string, string>) {
  const { year: _year, month: _month, ...rest } = filters;
  return rest;
}

function TrendChart({ year, filters, scale }: { year: number; filters: Record<string, string>; scale: MoneyScale }) {
  const palette = usePalette();
  const series = useApi<{ rows: SeriesRow[] }>("timeseries/", { ...withoutPeriod(filters), years: `${year - 1},${year}`, metrics: "net_ex_tax" });
  const option = useMemo(() => {
    const byYear = (y: number) => MONTHS.map((_, i) => series.data?.rows.find((r) => r.year === y && r.month === i + 1)?.net_ex_tax ?? null);
    const fmt = (v: number | null) => (v === null ? "—" : `${money(v, scale)} ${scale.label}`);
    return {
      ...baseOption(palette),
      tooltip: {
        ...(baseOption(palette).tooltip as object),
        valueFormatter: (v: number | null) => fmt(v),
      },
      xAxis: {
        type: "category", data: MONTHS, inverse: true, boundaryGap: false,
        axisLine: { lineStyle: { color: palette.line } }, axisTick: { show: false },
        axisLabel: { color: palette["text-secondary"] },
      },
      yAxis: {
        type: "value", position: "right", splitLine: { lineStyle: { color: palette.grid } },
        axisLabel: { color: palette["text-secondary"], formatter: (v: number) => money(v, scale) },
      },
      series: [
        { name: `سال ${faDigits(year - 1)}`, type: "line", data: byYear(year - 1), symbol: "circle", symbolSize: 7,
          lineStyle: { width: 2, type: "dashed", color: palette["series-prev"] }, itemStyle: { color: palette["series-prev"] } },
        { name: `سال ${faDigits(year)}`, type: "line", data: byYear(year), symbol: "circle", symbolSize: 8, connectNulls: false,
          lineStyle: { width: 2, color: palette["series-1"] }, itemStyle: { color: palette["series-1"], borderColor: palette["surface-1"], borderWidth: 2 },
},
      ],
    };
  }, [series.data, palette, scale, year]);
  if (series.error) return <ErrorBox message={series.error} />;
  if (series.loading) return <Loading height={320} />;
  return <Chart option={option} ariaLabel={`خالص بدون مالیات ماهانه، سال ${year} در مقایسه با ${year - 1}`} />;
}

export function Overview() {
  const { metrics, options } = useApp();
  const { filters, update } = useFilters();
  const [search] = useSearchParams();
  const kpis = useApi<KpiResponse>("kpis/", { ...filters, metrics: KPI_METRICS.join(",") });
  const byUnit = useApi<BreakdownResponse>("breakdown/", { ...filters, by: "target_unit", metrics: "net_ex_tax" });
  const byGroup = useApi<BreakdownResponse>("breakdown/", { ...filters, by: "product_group", metrics: "net_ex_tax" });
  const byChannel = useApi<BreakdownResponse>("breakdown/", { ...filters, by: "channel", metrics: "net_ex_tax" });

  const net = kpis.data?.values.net_ex_tax;
  const scale = pickMoneyScale([net?.value, net?.previous]);
  const year = Number(filters.year ?? options?.years.at(-1) ?? 0);
  const netMetric = metrics.net_ex_tax;

  return (
    <>
      <div className="page-head">
        <h1>خلاصه فروش</h1>
        {kpis.data && (
          <span className="sub">
            {faDigits(kpis.data.period.from)} تا {faDigits(kpis.data.period.to)} · مقایسه با {faDigits(kpis.data.previous_period.from)} تا {faDigits(kpis.data.previous_period.to)}
          </span>
        )}
      </div>
      <FilterBar />
      {kpis.error && <ErrorBox message={kpis.error} />}
      {kpis.data?.warnings.map((w) => <div key={w.code} className="notice warning">{w.message}</div>)}
      <div className="grid kpis">
        {KPI_METRICS.map((name) =>
          metrics[name] && kpis.data ? (
            <KpiTile key={name} metric={metrics[name]} value={kpis.data.values[name]} scale={scale} previousPeriod={kpis.data.previous_period} />
          ) : (
            <Loading key={name} height={112} />
          ),
        )}
      </div>

      <div className="stack">
        <Card title="روند ماهانه خالص بدون مالیات" unit={`${scale.label} · امسال در برابر پارسال`}
          actions={<Link to={{ pathname: "/trend", search: search.toString() }}>مقایسه سال‌های بیشتر ←</Link>}>
          <div className="legend" aria-hidden="true">
            <span><i style={{ width: 18, height: 3, background: "var(--series-1)" }} />سال {faDigits(year)}</span>
            <span><i style={{ width: 18, height: 0, borderTop: "2px dashed var(--series-prev)" }} />سال {faDigits(year - 1)}</span>
          </div>
          {year > 0 && <TrendChart year={year} filters={filters} scale={scale} />}
        </Card>

        <div className="grid two">
          {[
            { title: "به تفکیک واحد فروش", data: byUnit, by: "target_unit" },
            { title: "به تفکیک گروه کالا", data: byGroup, by: "product_group" },
            { title: "به تفکیک کانال", data: byChannel, by: "channel" },
          ].map(({ title, data, by }) => (
            <Card key={by} title={title} unit={`${scale.label} · سهم · تغییر نسبت به پارسال`}>
              {data.error && <ErrorBox message={data.error} />}
              {data.loading || !netMetric ? <Loading /> : data.data && data.data.rows.length > 0 ? (
                <BarList rows={data.data.rows} metric={netMetric} scale={scale}
                  onSelect={(row) => row.filter && update(row.filter)} />
              ) : (
                <Empty>داده‌ای برای این فیلترها نیست.</Empty>
              )}
            </Card>
          ))}
        </div>
      </div>
    </>
  );
}
