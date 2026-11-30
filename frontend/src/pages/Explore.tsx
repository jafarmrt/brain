import type { BreakdownResponse, BreakdownRow } from "../api";
import { Card, Delta, Empty, ErrorBox, Loading } from "../components/bits";
import { FilterBar } from "../components/FilterBar";
import { useApp } from "../context";
import { faDigits, faNumber, metricValue, percent, pickMoneyScale } from "../format";
import { useApi, useFilters, useUrlOption } from "../hooks";

const DIMENSIONS: { value: string; label: string; next?: string }[] = [
  { value: "target_unit", label: "واحد فروش", next: "product_group" },
  { value: "product_group", label: "گروه کالا", next: "level2" },
  { value: "org", label: "شعبه", next: "channel" },
  { value: "channel", label: "کانال", next: "section" },
  { value: "section", label: "بخش", next: "agent" },
  { value: "level0", label: "سطح صفر", next: "level1" },
  { value: "level1", label: "سطح یک", next: "level2" },
  { value: "level2", label: "سطح دو", next: "level3" },
  { value: "level3", label: "سطح سه (برند)", next: "level4" },
  { value: "level4", label: "سطح چهار", next: "product" },
  { value: "product", label: "کالا" },
  { value: "agent", label: "واسط فروش", next: "customer" },
  { value: "customer", label: "مشتری", next: "product" },
  { value: "customer_since", label: "سال معرفی مشتری" },
  { value: "city", label: "شهر", next: "customer" },
];

const COLUMNS = ["net_ex_tax", "qty_area", "discount_pct", "return_ratio", "invoice_count", "customer_count"];
const PAGE = 50;

function downloadCsv(rows: BreakdownRow[], header: string[], cells: (r: BreakdownRow) => (string | number | null)[], name: string) {
  const escape = (v: string | number | null) => `"${String(v ?? "").replace(/"/g, '""')}"`;
  const text = [header, ...rows.map(cells)].map((line) => line.map(escape).join(",")).join("\r\n");
  // BOM so Excel opens Persian text correctly.
  const blob = new Blob(["﻿" + text], { type: "text/csv;charset=utf-8" });
  const link = document.createElement("a");
  link.href = URL.createObjectURL(blob);
  link.download = name;
  link.click();
  URL.revokeObjectURL(link.href);
}

export function Explore() {
  const { metrics } = useApp();
  const { filters, update } = useFilters();
  const [by, setBy] = useUrlOption("by", "target_unit");
  const [sortMetric, setSort] = useUrlOption("sort", "net_ex_tax");
  const [limitText, setLimit] = useUrlOption("limit", String(PAGE));
  const limit = Number(limitText) || PAGE;
  const columns = [sortMetric, ...COLUMNS.filter((c) => c !== sortMetric)];
  const data = useApi<BreakdownResponse>("breakdown/", { ...filters, by, metrics: columns.join(",") });
  const dimension = DIMENSIONS.find((d) => d.value === by) ?? DIMENSIONS[0];
  const rows = data.data?.rows ?? [];
  const scale = pickMoneyScale(rows.map((r) => r.values.net_ex_tax));
  const sortDef = metrics[sortMetric];
  const max = Math.max(0, ...rows.map((r) => Math.abs(r.values[sortMetric] ?? 0)));

  function drill(row: BreakdownRow) {
    if (!row.filter) return;
    // One URL update: the new filter and the next level together.
    update({ ...row.filter, by: dimension.next ?? by, limit: null });
  }

  const visible = rows.slice(0, limit);
  return (
    <>
      <div className="page-head"><h1>تحلیل جزئیات</h1><span className="sub">روی هر ردیف کلیک کنید تا یک سطح پایین‌تر بروید</span></div>
      <FilterBar />
      <Card
        title={`به تفکیک ${dimension.label}`}
        unit={data.data ? `${faNumber(data.data.count)} ردیف · مبالغ به ${scale.label} · مقایسه با ${faDigits(data.data.previous_period.from)} تا ${faDigits(data.data.previous_period.to)}` : undefined}
        actions={
          <div style={{ display: "flex", gap: 10, flexWrap: "wrap", alignItems: "flex-end" }}>
            <label className="field"><span>تفکیک بر اساس</span>
              <select value={by} onChange={(e) => setBy(e.target.value)}>
                {DIMENSIONS.map((d) => <option key={d.value} value={d.value}>{d.label}</option>)}
              </select>
            </label>
            <label className="field"><span>مرتب‌سازی بر اساس</span>
              <select value={sortMetric} onChange={(e) => setSort(e.target.value)}>
                {COLUMNS.filter((c) => metrics[c]).map((c) => <option key={c} value={c}>{metrics[c].label}</option>)}
              </select>
            </label>
            <button type="button" className="icon-btn" disabled={!rows.length}
              onClick={() => downloadCsv(rows, [dimension.label, ...columns.map((c) => metrics[c]?.label ?? c), "سهم ٪", "تغییر ٪"],
                (r) => [r.label, ...columns.map((c) => r.values[c]), r.share_pct, r.change_pct[sortMetric]], `breakdown-${by}.csv`)}>
              خروجی اکسل (CSV)
            </button>
          </div>
        }
      >
        {data.error && <ErrorBox message={data.error} />}
        {data.loading ? <Loading height={300} /> : rows.length === 0 ? <Empty>داده‌ای برای این فیلترها نیست.</Empty> : (
          <div className="table-wrap">
            <table className="data">
              <thead>
                <tr>
                  <th>#</th>
                  <th>{dimension.label}</th>
                  {columns.map((c) => <th key={c} className="num">{metrics[c]?.label ?? c}</th>)}
                  <th className="num">سهم</th>
                  <th className="num">پارسال</th>
                  <th className="num">تغییر</th>
                </tr>
              </thead>
              <tbody>
                {visible.map((row, i) => {
                  const clickable = !!row.filter;
                  const value = row.values[sortMetric] ?? 0;
                  return (
                    <tr key={row.label + i} className={clickable ? "clickable" : undefined} onClick={clickable ? () => drill(row) : undefined}
                      tabIndex={clickable ? 0 : undefined} onKeyDown={clickable ? (e) => e.key === "Enter" && drill(row) : undefined}>
                      <td className="muted">{faNumber(i + 1)}</td>
                      <td>
                        <div>{row.label}</div>
                        <span className="inline-bar" style={{ width: `${max ? (Math.abs(value) / max) * 120 : 0}px` }} />
                      </td>
                      {columns.map((c) => {
                        const f = metricValue(row.values[c], metrics[c]?.unit ?? "count", scale);
                        return <td key={c} className="num">{f.text}</td>;
                      })}
                      <td className="num">{percent(row.share_pct)}</td>
                      <td className="num muted">{metricValue(row.previous[sortMetric], sortDef?.unit ?? "count", scale).text}</td>
                      <td className="num"><Delta change={row.change_pct[sortMetric]} higherIsBetter={sortDef?.higher_is_better} /></td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
        {rows.length > limit && (
          <button type="button" className="link-btn" onClick={() => setLimit(String(limit + PAGE))}>
            نمایش {faNumber(Math.min(PAGE, rows.length - limit))} ردیف دیگر (از {faNumber(rows.length)})
          </button>
        )}
      </Card>
    </>
  );
}
