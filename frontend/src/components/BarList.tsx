import type { BreakdownRow, MetricDef } from "../api";
import { metricValue, percent, type MoneyScale } from "../format";
import { Delta } from "./bits";

interface Props {
  rows: BreakdownRow[];
  metric: MetricDef;
  scale: MoneyScale;
  onSelect?: (row: BreakdownRow) => void;
  limit?: number;
}

/** Horizontal bars with direct labels: name, bar, value, share and change vs last year. */
export function BarList({ rows, metric, scale, onSelect, limit = 8 }: Props) {
  const shown = rows.slice(0, limit);
  const max = Math.max(0, ...shown.map((r) => r.values[metric.name] ?? 0));
  return (
    <div className="barlist">
      {shown.map((row) => {
        const value = row.values[metric.name] ?? 0;
        const formatted = metricValue(value, metric.unit, scale);
        const clickable = !!onSelect && !!row.filter;
        return (
          <div
            key={row.label}
            className={`bar-row${clickable ? " clickable" : ""}`}
            onClick={clickable ? () => onSelect!(row) : undefined}
            role={clickable ? "button" : undefined}
            tabIndex={clickable ? 0 : undefined}
            onKeyDown={clickable ? (e) => e.key === "Enter" && onSelect!(row) : undefined}
            title={`${row.label}: ${formatted.text} ${formatted.unit} — سهم ${percent(row.share_pct)}`}
          >
            <span className="name">{row.label}</span>
            <span className="bar" style={{ width: max > 0 ? `${Math.max(0, (value / max) * 100)}%` : 0 }} />
            <span className="val">
              {formatted.text} <span className="muted small">({percent(row.share_pct, 0)})</span>{" "}
              <Delta change={row.change_pct[metric.name]} higherIsBetter={metric.higher_is_better} />
            </span>
          </div>
        );
      })}
      {rows.length > limit && <span className="muted small">و {rows.length - limit} مورد دیگر</span>}
    </div>
  );
}
