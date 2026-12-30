import type { ReactNode } from "react";

import type { TargetCell, TargetReportResponse, TargetReportRow } from "../api";
import { Card, Delta, Empty, ErrorBox, Loading, PageHead, Tabs } from "../components/bits";
import { Icon } from "../components/Icon";
import { dimensionLabel } from "../dimensions";
import { columnValue, faDate, faDigits, MONTHS, percent, pickRowScale, UNIT_LABEL } from "../format";
import { useApi, useFilters, useUrlOption } from "../hooks";
import { downloadCsv, type Cell } from "../lists";
import { BehindLine, NoTargets, StatusLegend, StatusValue, TARGET_DIMS, TargetFilterBar, targetFilters, UnitsOnlyNote, useMeasure } from "../targets";

/** The monthly report: a month and the year up to it, against target and last year, on one page. */
export function TargetReport({ switcher }: { switcher: ReactNode }) {
  const { filters } = useFilters();
  const [measure] = useMeasure();
  const [by, setBy] = useUrlOption("rby", "target_unit");
  const response = useApi<TargetReportResponse>("targets/report/", { ...targetFilters(filters, ["month"]), measure, by });
  const d = response.data;
  const all = d ? [...d.rows, ...(d.total ? [d.total] : [])] : [];
  const scale = pickRowScale(all.map((r) => r.year_target));
  const max = Math.max(0, ...all.map((r) => Math.max(r.year_target ?? 0, r.period.actual)));
  const kind = measure === "amount" ? "rial" : "count";
  const value = (v: number | null | undefined) => columnValue(v, kind, scale, max);
  const month = d ? MONTHS[d.month - 1] : "";
  const year = faDigits(d?.year ?? "");
  const columns = (r: TargetReportRow) => (
    <>
      {[{ span: r.month, before: r.month_previous, change: r.month_change_pct }, { span: r.period, before: r.period_previous, change: r.period_change_pct }].map((s, i) => (
        [
          <td key={`p${i}`} className="num group-start">{s.span.target === undefined ? "—" : <StatusValue cell={s.span as TargetCell} field={i ? "pace_pct" : "attainment_pct"} />}</td>,
          <td key={`a${i}`} className="num main-value">{value(s.span.actual)}</td>,
          <td key={`t${i}`} className="num">{value(i ? s.span.expected_to_date : s.span.target)}</td>,
          <td key={`b${i}`} className="num">{value(s.before)}</td>,
          <td key={`d${i}`} className="num">{s.change === null ? "—" : <Delta change={s.change} />}</td>,
        ]
      ))}
      <td className="num group-start">{value(r.year_target)}</td>
    </>
  );
  const csv = (r: TargetReportRow): Cell[] => [r.year_target, r.month.target ?? null, r.month.actual, r.month.attainment_pct ?? null, r.month_previous, r.month_change_pct,
    r.period.expected_to_date ?? null, r.period.actual, r.period.pace_pct ?? null, r.period_previous, r.period_change_pct];

  return (
    <>
      <PageHead title="هدف و عملکرد">{d && <>گزارش {month} {year}{d.month_complete ? "" : `، داده تا ${faDate(d.as_of)}`}</>}</PageHead>
      <TargetFilterBar options={d?.options} month="آخرین ماه" />
      {switcher}
      <Card title={`${month} و از اول سال، در برابر هدف و پارسال`} unit={measure === "amount" ? scale.label : by === "product_group" ? "هر سطر با واحد خودش" : UNIT_LABEL[d?.rows[0]?.unit ?? ""]} actions={
        <button type="button" className="btn" disabled={!d?.rows.length || response.loading} onClick={() => d && downloadCsv([...d.rows, ...(d.total ? [{ ...d.total, label: "کل" }] : [])],
          [dimensionLabel(by), "هدف سال", `هدف ${month}`, `فروش ${month}`, "درصد تحقق ماه", `فروش ${month} پارسال`, "درصد تغییر ماه", "برنامه از اول سال", "فروش از اول سال", "درصد از برنامه", "فروش پارسال تا همین روز", "درصد تغییر دوره"],
          (r) => [r.label, ...csv(r)], `target-report-${d.year}-${d.month}.csv`)}>
          <Icon name="download" size={18} /> خروجی اکسل
        </button>}>
        <Tabs value={by} onChange={setBy} options={TARGET_DIMS.map((v) => ({ value: v as string, label: dimensionLabel(v) }))} />
        {response.error && <ErrorBox message={response.error} />}
        {response.loading ? <Loading height={300} /> : d && (d.rows.length === 0 ? <Empty><NoTargets what={`هدفی به تفکیک ${dimensionLabel(by)}`} /></Empty> : (
          <>
            <p className="lead-text">
              {d.total?.month.started === false ? <>{month} هنوز شروع نشده است. </> : d.total?.month.target !== undefined && <>در {month} <b>{percent(d.total.month.attainment_pct, 0)}</b> هدف ماه فروخته شده و از اول سال <b>{percent(d.total.period.pace_pct, 0)}</b> برنامه. </>}
              <BehindLine what={dimensionLabel(by)} rows={d.rows.map((r) => ({ label: r.label, unit: measure === "quantity" ? r.unit : undefined, cell: r.period }))} />
            </p>
            <StatusLegend />
            <div className="table-wrap">
              <table className="data sticky-name grouped">
                <thead>
                  <tr><th scope="col" rowSpan={2}>{dimensionLabel(by)}</th>                    <th scope="colgroup" colSpan={5} className="group-start">{month}{d.month_complete ? "" : " (تا امروز)"}</th><th scope="colgroup" colSpan={5} className="group-start">از اول سال تا {faDate(d.as_of)}</th><th scope="col" rowSpan={2} className="num group-start">هدف سال</th></tr>
                  <tr>{["تحقق", "فروش", "هدف ماه", "پارسال", "تغییر", "از برنامه", "فروش", "برنامه", "پارسال", "تغییر"].map((h, i) => <th key={i} scope="col" className={`num${i % 5 ? "" : " group-start"}`}>{h}</th>)}</tr>
                </thead>
                <tbody>{d.rows.map((r) => <tr key={r.label}><th scope="row">{r.label}{measure === "quantity" && by === "product_group" && ` (${UNIT_LABEL[r.unit] ?? r.unit})`}</th>{columns(r)}</tr>)}</tbody>
                {d.total && <tfoot><tr><th scope="row">کل{measure === "quantity" && ` (${UNIT_LABEL[d.total.unit] ?? ""})`}</th>{columns(d.total)}</tr></tfoot>}
              </table>
            </div>
            <p className="muted small">«برنامه» سهمی از هدف سال است که تا این روز باید فروخته می‌شد. ستون‌های پارسال تا همین روز از سال قبل حساب شده‌اند.</p>
            <UnitsOnlyNote shown={d.units_only && !filters.target_unit} />
          </>
        ))}
      </Card>
    </>
  );
}
