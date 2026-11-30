import { useMemo } from "react";

import type { SeriesRow } from "../api";
import { Card, ErrorBox, Loading } from "../components/bits";
import { baseOption, Chart, SERIES, usePalette } from "../components/Chart";
import { FilterBar } from "../components/FilterBar";
import { useApp } from "../context";
import { faDigits, metricValue, MONTHS, pickMoneyScale } from "../format";
import { useApi, useFilters, useUrlOption } from "../hooks";

const TREND_METRICS = ["net_ex_tax", "sales_ex_tax", "returns_ex_tax", "deductions", "discount_pct", "return_ratio",
  "invoice_count", "customer_count", "avg_invoice", "qty_area", "qty_length"];
const MAX_YEARS = 8;

export function Trend() {
  const { metrics, options } = useApp();
  const { filters } = useFilters();
  const [metricName, setMetric] = useUrlOption("metric", "net_ex_tax");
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

  const option = useMemo(() => ({
    ...baseOption(palette),
    tooltip: { ...(baseOption(palette).tooltip as object), valueFormatter: (v: number | null) => {
      const f = metricValue(v, metric?.unit ?? "count", scale); return `${f.text} ${f.unit}`;
    } },
    xAxis: { type: "category", data: MONTHS, inverse: true, boundaryGap: false, axisTick: { show: false },
      axisLine: { lineStyle: { color: palette.line } }, axisLabel: { color: palette["text-secondary"] } },
    yAxis: { type: "value", position: "right", splitLine: { lineStyle: { color: palette.grid } },
      axisLabel: { color: palette["text-secondary"], formatter: (v: number) => metricValue(v, metric?.unit ?? "count", scale).text } },
    series: selected.map((year) => ({
      name: faDigits(year), type: "line", symbol: "circle", symbolSize: 7,
      data: MONTHS.map((_, i) => valueOf(year, i + 1)),
      lineStyle: { width: 2, color: colourOf(year) }, itemStyle: { color: colourOf(year), borderColor: palette["surface-1"], borderWidth: 2 },
    })),
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }), [series.data, palette, metricName, selected.join(","), scale]);

  function toggle(year: number) {
    const next = selected.includes(year) ? selected.filter((y) => y !== year) : [...selected, year].slice(-MAX_YEARS);
    setYears(next.sort().join(","));
  }

  return (
    <>
      <div className="page-head"><h1>روند ماهانه</h1><span className="sub">مقایسه ماه‌به‌ماه سال‌ها</span></div>
      <FilterBar showPeriod={false} />
      <Card
        title={metric?.label ?? ""}
        unit={metric?.unit === "rial" ? scale.label : metricValue(0, metric?.unit ?? "count", scale).unit}
        actions={
          <label className="field">
            <span>شاخص</span>
            <select value={metricName} onChange={(e) => setMetric(e.target.value)}>
              {TREND_METRICS.filter((m) => metrics[m]).map((m) => <option key={m} value={m}>{metrics[m].label}</option>)}
            </select>
          </label>
        }
      >
        <div className="year-chips" role="group" aria-label="سال‌ها">
          {allYears.map((y) => (
            <button key={y} type="button" aria-pressed={selected.includes(y)} onClick={() => toggle(y)}
              style={selected.includes(y) ? { color: colourOf(y) } : undefined}>
              <i style={{ background: selected.includes(y) ? colourOf(y) : "var(--track)" }} />
              <span style={{ color: "var(--text-primary)" }}>{faDigits(y)}</span>
            </button>
          ))}
        </div>
        <p className="muted small">حداکثر {faDigits(MAX_YEARS)} سال هم‌زمان؛ برای خوانایی، ۲ تا ۴ سال پیشنهاد می‌شود.</p>
        {series.error && <ErrorBox message={series.error} />}
        {series.loading ? <Loading height={340} /> : selected.length > 0 && <Chart option={option} height={360} ariaLabel={`${metric?.label} ماهانه برای سال‌های ${selected.join("، ")}`} />}
      </Card>
      <div style={{ height: 14 }} />
      <Card title="جدول داده">
        <div className="table-wrap">
          <table className="data">
            <thead><tr><th>ماه</th>{selected.map((y) => <th key={y} className="num">{faDigits(y)}</th>)}</tr></thead>
            <tbody>
              {MONTHS.map((m, i) => (
                <tr key={m}><td>{m}</td>{selected.map((y) => <td key={y} className="num">{metricValue(valueOf(y, i + 1), metric?.unit ?? "count", scale).text}</td>)}</tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>
    </>
  );
}
