import { useState } from "react";

import type { KpiValue, MetricDef, PeriodRange } from "../api";
import { faDigits, metricValue, type MoneyScale } from "../format";
import { Delta, MetricInfo } from "./bits";

interface Props {
  metric: MetricDef;
  value: KpiValue | undefined;
  scale: MoneyScale;
  previousPeriod?: PeriodRange;
}

export function KpiTile({ metric, value, scale, previousPeriod }: Props) {
  const [open, setOpen] = useState(false);
  const current = metricValue(value?.value, metric.unit, scale);
  const previous = metricValue(value?.previous, metric.unit, scale);
  return (
    <>
      <button type="button" className="card kpi" onClick={() => setOpen(true)} aria-haspopup="dialog">
        <span className="label">{metric.label}</span>
        <span className="value">
          {current.text}
          {current.unit && <span className="u">{current.unit}</span>}
        </span>
        <Delta change={value?.change_pct} higherIsBetter={metric.higher_is_better} label="نسبت به دوره مشابه پارسال" />
        <span className="prev">پارسال: {previous.text} {previous.unit}</span>
      </button>
      {open && (
        <MetricInfo
          metric={metric}
          onClose={() => setOpen(false)}
          extra={
            previousPeriod && (
              <dl>
                <dt>دوره مقایسه</dt>
                <dd>{faDigits(previousPeriod.from)} تا {faDigits(previousPeriod.to)}</dd>
              </dl>
            )
          }
        />
      )}
    </>
  );
}
