import type { BreakdownRow, MetricDef } from "../api";
import { faNumber, metricValue, percent, type MoneyScale } from "../format";
import { Delta } from "./bits";

interface Props {
  rows: BreakdownRow[];
  metric: MetricDef;
  scale: MoneyScale;
  onSelect?: (row: BreakdownRow) => void;
  limit?: number;
  /** Off where the period has no comparable year before it. */
  showChange?: boolean;
}

/** Ranked bars: name and numbers on one line, the bar across the full width under them. */
export function BarList({ rows, metric, scale, onSelect, limit = 8, showChange = true }: Props) {
  const shown = rows.slice(0, limit);
  const max = Math.max(0, ...shown.map((r) => r.values[metric.name] ?? 0));
  return (
    <div className="barlist">
      {shown.map((row) => {
        const value = row.values[metric.name] ?? 0;
        const formatted = metricValue(value, metric.unit, scale);
        const body = (
          <>
            <span className="name">{row.label}</span>
            <span className="val"><b>{formatted.text}</b></span>
            <span className="share">{percent(row.share_pct, 0)}</span>
            {showChange && <Delta change={row.change_pct[metric.name]} higherIsBetter={metric.higher_is_better} />}
            <span className="bar"><i style={{ width: max > 0 ? `${Math.max(0, (value / max) * 100)}%` : 0 }} /></span>
          </>
        );
        return onSelect && row.filter ? (
          <button key={row.label} type="button" className="bar-row" onClick={() => onSelect(row)} title={`باز کردن ${row.label}`}>{body}</button>
        ) : (
          <div key={row.label} className="bar-row">{body}</div>
        );
      })}
      {rows.length > limit && <span className="muted small">و {faNumber(rows.length - limit)} مورد دیگر</span>}
    </div>
  );
}
