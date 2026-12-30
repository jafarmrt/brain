import { useMemo } from "react";
import { Link, useParams } from "react-router-dom";

import type { BreakdownResponse, CustomerProfile } from "../api";
import { BarList } from "../components/BarList";
import { Card, ErrorBox, Loading, PageHead } from "../components/bits";
import { baseOption, Chart, usePalette } from "../components/Chart";
import { Icon } from "../components/Icon";
import { useApp } from "../context";
import { rememberLabel } from "../dimensions";
import { columnValue, faDate, faDigits, faNumber, metricValue, money, pickMoneyScale } from "../format";
import { useApi, useFilters } from "../hooks";

/** The rhythm in one sentence: what is usual for this customer, and where they are now. */
function rhythm(c: CustomerProfile): string {
  const last = c.days_since === 0 ? "آخرین خرید همین امروزِ داده بوده است" : `${faNumber(c.days_since)} روز از آخرین خریدش گذشته است`;
  if (c.interval_days === null) return `${last}. در سال‌های اخیر آن‌قدر خرید نکرده که ریتم مشخصی داشته باشد.`;
  return `معمولاً هر ${faNumber(Math.max(1, Math.round(c.interval_days)))} روز یک بار خرید می‌کند و ${last}.`;
}

/** Everything about one customer on one page. */
export function CustomerFile() {
  const { code = "" } = useParams();
  const { metrics, can } = useApp();
  const { filters } = useFilters();
  const kind = filters.kind;
  const file = useApi<CustomerProfile>(`customers/${encodeURIComponent(code)}/`, { kind });
  const c = file.data;
  const products = useApi<BreakdownResponse>(c ? "breakdown/" : null, { kind, customer: code, by: "product", metrics: "net_ex_tax", from: c?.first, to: c?.as_of });
  const palette = usePalette();
  const scale = pickMoneyScale(c?.years.map((y) => y.values.net_ex_tax) ?? []);

  const option = useMemo(() => {
    if (!c) return {};
    // Every year from the first purchase on, so a year without purchases shows as a gap.
    const newest = Number(c.as_of.split("/")[0]);
    const oldest = c.years.at(-1)?.year ?? newest;
    const years = Array.from({ length: newest - oldest + 1 }, (_, i) => oldest + i);
    const fmt = (v: number) => `${money(v, scale)} ${scale.label}`;
    return {
      ...baseOption(palette),
      tooltip: { ...(baseOption(palette).tooltip as object), axisPointer: { type: "none" }, valueFormatter: fmt },
      xAxis: { type: "category", data: years.map(faDigits), inverse: true, axisTick: { show: false }, axisLine: { lineStyle: { color: palette.line } },
        axisLabel: { color: palette["text-secondary"] } },
      yAxis: { type: "value", position: "right", splitNumber: 3, splitLine: { lineStyle: { color: palette.grid } },
        axisLabel: { color: palette["text-secondary"], formatter: (v: number) => money(v, scale) } },
      series: [{ name: "خالص بدون مالیات", type: "bar", barMaxWidth: 36, itemStyle: { color: palette["series-1"], borderRadius: [4, 4, 0, 0] },
        data: years.map((y) => c.years.find((r) => r.year === y)?.values.net_ex_tax ?? 0) }],
    };
  }, [c, palette, scale]);

  if (file.error) return <><PageHead title="پرونده مشتری" /><ErrorBox message={file.error} /></>;
  if (!c) return <><PageHead title="پرونده مشتری" /><Loading height={420} /></>;
  const search = (extra: Record<string, string>) =>
    new URLSearchParams({ ...(kind ? { kind } : {}), customer: c.code, ...extra }).toString();
  const newestYear = c.as_of.split("/")[0];
  const largest = (m: string) => Math.max(0, ...c.years.map((y) => Math.abs(y.values[m] ?? 0)));
  const remember = () => rememberLabel("customer", c.code, c.name);
  return (
    <>
      <nav className="trail" aria-label="مسیر">
        <Link to="/customers">مشتریان</Link><span><Icon name="chevron" size={14} /><b>{c.name}</b></span>
      </nav>
      <PageHead title={c.name}>
        {[`کد ${faDigits(c.code)}`, c.city, c.agent && `واسط: ${c.agent}`, c.since_year && `مشتری از سال ${faDigits(c.since_year)}`].filter(Boolean).join("، ")}
      </PageHead>
      <div className="stack">
        <Card className="headline">
          <div>
            <h2 className={`customer-status ${c.status.name}`}><i className="dot" aria-hidden="true" /> {c.status.label}</h2>
            <p className="muted">{rhythm(c)}</p>
          </div>
          <div className="facts">
            <div className="fact"><span>آخرین خرید</span><b>{faDate(c.last)}</b></div>
            <div className="fact"><span>نخستین خرید</span><b>{faDate(c.first)}</b></div>
            <div className="fact"><span>خرید یک سال تا آخرین خرید</span><b>{money(c.year_amount, scale)}</b><small>{scale.label}</small></div>
            {["net_ex_tax", "invoice_count", "avg_invoice"].map((m) => {
              const f = metricValue(c.total[m], metrics[m]?.unit ?? "count", scale);
              return <div key={m} className="fact"><span>{metrics[m]?.label}، از آغاز</span><b>{f.text}</b><small>{f.unit}</small></div>;
            })}
          </div>
          <div className="verdict-actions start">
            {can("explore") && <Link className="btn" onClick={remember} to={{ pathname: "/explore", search: search({ view: "lines", year: c.last.split("/")[0] }) }}>ریز فاکتورهای {faDigits(c.last.split("/")[0])}</Link>}
            {can("why") && <Link className="btn" onClick={remember} to={{ pathname: "/why", search: search({ year: newestYear, by: "level2" }) }}>علت تغییر خرید</Link>}
          </div>
        </Card>
        <div className="grid halves">
          <Card className="chart-card" title="خرید سال به سال" unit={`خالص بدون مالیات، ${scale.label}؛ ${faDigits(newestYear)} تا ${faDate(c.as_of)} است`}>
            <Chart option={option} height="fill" ariaLabel={`خرید سالانه ${c.name}`} />
          </Card>
          <Card title="چه چیزی می‌خرد؟" unit={`از آغاز، ${scale.label} و سهم از کل خرید`}>
            {products.error && <ErrorBox message={products.error} />}
            {products.loading || !metrics.net_ex_tax ? <Loading height={240} /> : products.data && (
              <BarList rows={products.data.rows.filter((r) => r.values.net_ex_tax)} metric={metrics.net_ex_tax} scale={scale} limit={6} showChange={false} />
            )}
          </Card>
        </div>
        <Card title="همه سال‌ها" unit={`مبالغ به ${scale.label}`}>
          <div className="table-wrap">
            <table className="data">
              <thead><tr><th scope="col">سال</th>{c.metrics.map((m) => <th key={m} scope="col" className="num">{metrics[m]?.label}</th>)}</tr></thead>
              <tbody>
                {c.years.map((y) => (
                  <tr key={y.year}><th scope="row">{faDigits(y.year)}</th>
                    {c.metrics.map((m) => <td key={m} className="num">{columnValue(y.values[m], metrics[m]?.unit ?? "count", scale, largest(m))}</td>)}</tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
      </div>
    </>
  );
}
