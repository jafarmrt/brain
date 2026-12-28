import { useMemo, useState, type ReactNode } from "react";

import type { SeriesRow } from "../api";
import { Card, ErrorBox, Loading, PageHead, Segmented } from "../components/bits";
import { baseOption, Chart, SERIES, usePalette } from "../components/Chart";
import { FilterBar, PillSelect } from "../components/FilterBar";
import { useApp } from "../context";
import { columnValue, faDigits, metricValue, MONTHS, pickMoneyScale } from "../format";
import { useApi, useFilters, useUrlOption } from "../hooks";
import { Daily } from "./Daily";

const TREND_METRICS = ["net_ex_tax", "sales_ex_tax", "returns_ex_tax", "deductions", "discount_pct", "return_ratio",
  "invoice_count", "customer_count", "avg_invoice", "qty_area", "qty_length"];
const MAX_YEARS = 8;
const RECENT_YEARS = 6;

/** Months of several years, or the days of one month. */
export function Trend() {
  const [view, setView] = useUrlOption("view", "month");
  const switcher = (
    <div className="view-row">
      <Segmented label="نوع نمایش" value={view === "day" ? "day" : "month"} onChange={setView}
        options={[{ value: "month", label: "ماه به ماه" }, { value: "day", label: "روز به روز" }]} />
    </div>
  );
  return view === "day" ? <Daily switcher={switcher} /> : <Monthly switcher={switcher} />;
}

function Monthly({ switcher }: { switcher: ReactNode }) {
  const { metrics, options } = useApp();
  const { filters } = useFilters();
  const [metricName, setMetric] = useUrlOption("metric", "net_ex_tax");
  const [showAll, setShowAll] = useState(false);
  const allYears = options?.years ?? [];
  const [yearsParam, setYears] = useUrlOption("years", "");
  const selected = (yearsParam ? yearsParam.split(",").map(Number) : allYears.slice(-3)).filter((y) => allYears.includes(y)).sort();
  const palette = usePalette();
  const { year: _y, month: _m, ...rest } = filters;
  const series = useApi<{ rows: SeriesRow[] }>(selected.length ? "timeseries/" : null, { ...rest, years: selected.join(","), metrics: metricName });
  const metric = metrics[metricName];

  // Colour follows the year, never the selection: counted back from the newest year in the data,
  // so this year is always slot 1, last year slot 2, … (the validated palette order).
  const newest = allYears.at(-1) ?? 0;
  const colourOf = (year: number) => palette[SERIES[(newest - year) % SERIES.length]];
  const valueOf = (year: number, month: number) => series.data?.rows.find((r) => r.year === year && r.month === month)?.[metricName] ?? null;
  const scale = pickMoneyScale((series.data?.rows ?? []).map((r) => r[metricName]));

  const largest = Math.max(0, ...(series.data?.rows ?? []).map((r) => Math.abs(r[metricName] ?? 0)));

  const option = useMemo(() => ({
    ...baseOption(palette),
    tooltip: { ...(baseOption(palette).tooltip as object), valueFormatter: (v: number | null) => {
      const f = metricValue(v, metric?.unit ?? "count", scale); return `${f.text} ${f.unit}`;
    } },
    xAxis: { type: "category", data: MONTHS, inverse: true, axisTick: { show: false },
      axisLine: { lineStyle: { color: palette.line } }, axisLabel: { color: palette["text-secondary"] } },
    yAxis: { type: "value", position: "right", splitNumber: 4, splitLine: { lineStyle: { color: palette.grid } },
      axisLabel: { color: palette["text-secondary"], formatter: (v: number) => metricValue(v, metric?.unit ?? "count", scale).text } },
    series: selected.map((year) => ({
      name: faDigits(year), type: "line", symbol: "circle", symbolSize: 7,
      data: MONTHS.map((_, i) => valueOf(year, i + 1)),
      lineStyle: { width: year === newest ? 3 : 2, color: colourOf(year) }, itemStyle: { color: colourOf(year), borderColor: palette["surface-1"], borderWidth: 2 },
    })),
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }), [series.data, palette, metricName, selected.join(","), scale]);

  function toggle(year: number) {
    const next = selected.includes(year) ? selected.filter((y) => y !== year) : [...selected, year].slice(-MAX_YEARS);
    setYears(next.sort().join(","));
  }

  // Newest first; older years stay folded unless one of them is selected.
  const yearsShown = [...allYears].reverse().filter((y, i) => showAll || i < RECENT_YEARS || selected.includes(y));
  const unit = metric?.unit === "rial" ? scale.label : metricValue(0, metric?.unit ?? "count", scale).unit;
  const [latestY, latestM, latestD] = (options?.freshness.latest_data_date ?? "").split("/").map(Number);
  const partial = selected.includes(latestY) && latestM ? `${MONTHS[latestM - 1]} ${faDigits(latestY)} تا روز ${faDigits(latestD)} است` : null;

  return (
    <>
      <PageHead title="روند فروش">مقایسه ماه‌به‌ماه سال‌ها</PageHead>
      <FilterBar showPeriod={false} />
      {switcher}
      <div className="stack">
        <Card
          title={metric?.label ?? ""}
          unit={[unit, partial].filter(Boolean).join("؛ ")}
          actions={
            <PillSelect label="شاخص" value={metricName} onChange={setMetric}>
              {TREND_METRICS.filter((m) => metrics[m]).map((m) => <option key={m} value={m}>{metrics[m].label}</option>)}
            </PillSelect>
          }
        >
          {metric && <p className="muted small">{metric.description}</p>}
          <div className="year-chips" role="group" aria-label="سال‌ها">
            {yearsShown.map((y) => (
              <button key={y} type="button" aria-pressed={selected.includes(y)} onClick={() => toggle(y)}
                style={selected.includes(y) ? { borderColor: colourOf(y) } : undefined}>
                <i style={{ background: selected.includes(y) ? colourOf(y) : "var(--track)" }} />
                {faDigits(y)}
              </button>
            ))}
            {allYears.length > RECENT_YEARS && (
              <button type="button" className="plain" onClick={() => setShowAll(!showAll)}>{showAll ? "فقط سال‌های اخیر" : "سال‌های قدیمی‌تر"}</button>
            )}
          </div>
          {selected.length > 4 && <p className="muted small">با بیش از ۴ سال، نمودار شلوغ می‌شود. حداکثر {faDigits(MAX_YEARS)} سال هم‌زمان نمایش داده می‌شود.</p>}
          {series.error && <ErrorBox message={series.error} />}
          {series.loading ? <Loading height={360} /> : selected.length > 0 && !series.error && <Chart option={option} height={360} ariaLabel={`${metric?.label} ماهانه برای سال‌های ${selected.map(faDigits).join("، ")}`} />}
        </Card>
        <Card title="همین عددها در جدول" unit={unit}>
          <div className="table-wrap">
            <table className="data">
              <thead><tr><th>ماه</th>{selected.map((y) => <th key={y} className="num">{faDigits(y)}</th>)}</tr></thead>
              <tbody>
                {MONTHS.map((m, i) => (
                  <tr key={m}><th scope="row">{m}</th>{selected.map((y) => <td key={y} className="num">{columnValue(valueOf(y, i + 1), metric?.unit ?? "count", scale, largest)}</td>)}</tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
      </div>
    </>
  );
}
