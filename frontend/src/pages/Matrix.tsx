import type { ReactNode } from "react";

import type { MatrixResponse } from "../api";
import { Card, Empty, ErrorBox, Loading, PageHead } from "../components/bits";
import { FilterBar, PillSelect } from "../components/FilterBar";
import { Icon } from "../components/Icon";
import { useApp } from "../context";
import { DIMENSION_GROUPS, dimensionLabel, nextDimension, rememberLabel } from "../dimensions";
import { columnValue, faNumber, faRange, pickMoneyScale, UNIT_LABEL } from "../format";
import { useApi, useFilters, useUrlOption } from "../hooks";
import { downloadCsv } from "../lists";

const METRICS = ["net_ex_tax", "discount_pct", "return_ratio", "qty_area", "qty_length", "invoice_count", "customer_count", "avg_invoice"];
const ACROSS = [
  { value: "month_of_year", label: "ماه" }, { value: "org", label: "شعبه" }, { value: "channel", label: "کانال" },
  { value: "target_unit", label: "واحد فروش" }, { value: "product_group", label: "گروه کالا" }, { value: "level1", label: "سطح یک" },
];
const STRONGEST = 38; // percent of the hue in the darkest cell; text stays readable on it

/** One metric in two directions, shaded by size: discounts per group and channel, sales per product and month… */
export function Matrix({ switcher }: { switcher: ReactNode }) {
  const { metrics } = useApp();
  const { filters, update } = useFilters();
  const [by, setBy] = useUrlOption("by", "level2");
  const [across, setAcross] = useUrlOption("across", "month_of_year");
  const [metricName, setMetric] = useUrlOption("metric", "net_ex_tax");
  const matrix = useApi<MatrixResponse>(by === across ? null : "matrix/", { ...filters, by, across, metrics: metricName });
  const data = matrix.data;
  const metric = metrics[metricName];
  const unit = metric?.unit ?? "count";
  const cells = data?.rows.flatMap((r) => r.cells).filter((v): v is number => v !== null && v !== undefined) ?? [];
  const largest = Math.max(0, ...cells);
  const smallest = unit === "pct" ? Math.min(largest, ...cells) : 0;
  const scale = pickMoneyScale([...cells]);
  const text = (v: number | null | undefined) => columnValue(v, unit, scale, largest);
  const shade = (v: number | null | undefined) => {
    if (v === null || v === undefined || v <= smallest || largest === smallest) return undefined;
    return { background: `color-mix(in srgb, var(--series-1) ${Math.round(((v - smallest) / (largest - smallest)) * STRONGEST)}%, transparent)` };
  };
  const next = nextDimension(by, filters);
  const acrossLabel = ACROSS.find((a) => a.value === across)?.label ?? across;
  const unitText = unit === "rial" ? scale.label : unit === "pct" ? "درصد" : UNIT_LABEL[unit];

  return (
    <>
      <PageHead title="تحلیل جزئیات">{data && faRange(data.period.from, data.period.to)}</PageHead>
      <FilterBar />
      <div className="view-row">{switcher}</div>
      <Card title={`${metric?.label ?? ""} به تفکیک ${dimensionLabel(by)} و ${acrossLabel}`}
        unit={[unitText, data && data.count > data.rows.length && `${faNumber(data.rows.length)} ردیف پرفروش از ${faNumber(data.count)}`, data && data.hidden_columns > 0 && `${faNumber(data.hidden_columns)} ستون کم‌فروش‌تر نمایش داده نشده`].filter(Boolean).join("؛ ")}
        actions={
          <button type="button" className="btn" disabled={!data?.rows.length}
            onClick={() => data && downloadCsv(data.rows, [dimensionLabel(by), ...data.columns.map((c) => c.label), "کل"], (r) => [r.label, ...r.cells.map((c) => c ?? null), r.total], `matrix-${by}-${across}.csv`)}>
            <Icon name="download" size={18} /> خروجی اکسل
          </button>
        }>
        <div className="list-tools">
          <div className="status-chips">
            <PillSelect label="شاخص" value={metricName} onChange={setMetric}>
              {METRICS.filter((m) => metrics[m]).map((m) => <option key={m} value={m}>{metrics[m].label}</option>)}
            </PillSelect>
            <PillSelect label="سطرها" value={by} onChange={setBy}>
              {DIMENSION_GROUPS.map((g) => <optgroup key={g.label} label={g.label}>{g.items.filter((d) => d.value !== across).map((d) => <option key={d.value} value={d.value}>{d.label}</option>)}</optgroup>)}
            </PillSelect>
            <PillSelect label="ستون‌ها" value={across} onChange={setAcross}>
              {ACROSS.filter((a) => a.value !== by).map((a) => <option key={a.value} value={a.value}>{a.label}</option>)}
            </PillSelect>
          </div>
        </div>
        {metric && <p className="muted small">{metric.description} ردیف‌ها از پرفروش‌ترین چیده شده‌اند و رنگ پررنگ‌تر یعنی عدد بزرگ‌تر.</p>}
        {matrix.error && <ErrorBox message={matrix.error} />}
        {matrix.loading ? <Loading height={360} /> : data && (data.rows.length === 0 ? <Empty>برای این فیلترها فروشی ثبت نشده است.</Empty> : (
          <div className="table-wrap">
            <table className="data sticky-name matrix">
              <thead><tr><th scope="col">{dimensionLabel(by)}</th>{data.columns.map((c, i) => <th key={c.label + i} scope="col" className="num">{c.label}</th>)}<th scope="col" className="num">کل</th></tr></thead>
              <tbody>
                {data.rows.map((r, i) => (
                  <tr key={r.label + i}>
                    <th scope="row">{r.filter && next ? (
                      <button type="button" onClick={() => {
                        for (const [k, v] of Object.entries(r.filter!)) rememberLabel(k, v, r.label);
                        update({ ...r.filter, by: next === across ? nextDimension(next, filters) : next });
                      }}>{r.label} <Icon name="chevron" size={14} /></button>
                    ) : r.label}</th>
                    {r.cells.map((v, j) => <td key={j} className="num" style={shade(v)}>{text(v)}</td>)}
                    <td className="num main-value">{text(r.total)}</td>
                  </tr>
                ))}
              </tbody>
              <tfoot><tr><th scope="row">کل</th>{data.columns.map((c, i) => <td key={i} className="num">{text(c.total)}</td>)}<td className="num">{text(data.total)}</td></tr></tfoot>
            </table>
          </div>
        ))}
      </Card>
    </>
  );
}
