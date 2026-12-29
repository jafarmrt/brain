import { useState } from "react";

import type { KpiValue, MetricDef, PeriodRange } from "../api";
import { changeDirection, faRange, metricValue, type MoneyScale } from "../format";
import { Delta, MetricInfo } from "./bits";
import { Icon } from "./Icon";

interface Props {
  metric: MetricDef;
  value: KpiValue | undefined;
  scale: MoneyScale;
  previousPeriod?: PeriodRange;
}

/** For a percentage, «۴٪ more than 11٪» is easy to misread, so say only which way it moved from last year's figure. */
function RateChange({ value, metric, previous }: { value: KpiValue | undefined; metric: MetricDef; previous: string }) {
  const change = value?.change_pct;
  if (change === null || change === undefined) return <span className="delta flat">پارسال داده‌ای نبود</span>;
  if (Math.abs(change) < 0.05) return <span className="delta flat">مثل پارسال ({previous})</span>;
  return (
    <span className={`delta ${changeDirection(change, metric.higher_is_better)}`}>
      {change > 0 ? "▲ بیشتر" : "▼ کمتر"} از پارسال
    </span>
  );
}

export function KpiTile({ metric, value, scale, previousPeriod }: Props) {
  const [open, setOpen] = useState(false);
  const current = metricValue(value?.value, metric.unit, scale);
  const previous = metricValue(value?.previous, metric.unit, scale);
  return (
    <>
      <button type="button" className="card kpi" onClick={() => setOpen(true)} aria-haspopup="dialog">
        <span className="label">{metric.label} <Icon name="info" size={15} /></span>
        <span className="value">
          {current.text}
          {current.unit && <span className="u">{current.unit}</span>}
        </span>
        {metric.unit === "pct"
          ? <RateChange value={value} metric={metric} previous={previous.text} />
          : <Delta change={value?.change_pct} higherIsBetter={metric.higher_is_better} words />}
        <span className="prev">پارسال: {previous.text}</span>
      </button>
      {open && (
        <MetricInfo
          metric={metric}
          onClose={() => setOpen(false)}
          extra={previousPeriod && <p className="muted small">مقایسه با {faRange(previousPeriod.from, previousPeriod.to)}</p>}
        />
      )}
    </>
  );
}
