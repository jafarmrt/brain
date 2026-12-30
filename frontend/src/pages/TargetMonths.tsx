import { useMemo, type ReactNode } from "react";

import type { TargetProgressResponse } from "../api";
import { Bullet } from "../components/Bullet";
import { Card, Empty, ErrorBox, Loading, PageHead, Status } from "../components/bits";
import { baseOption, Chart, usePalette } from "../components/Chart";
import { Icon } from "../components/Icon";
import { useApp } from "../context";
import { columnValue, faDate, faDigits, faNumber, money, MONTHS, percent, pickMoneyScale, UNIT_LABEL } from "../format";
import { useApi, useFilters } from "../hooks";
import { downloadCsv } from "../lists";
import { NoTargets, StatusLegend, StatusValue, TARGET_DIMS, TargetFilterBar, targetFilters, UnitsOnlyNote, useMeasure } from "../targets";

type Month = TargetProgressResponse["months"][number];

/** Where the year stands, in words: total, months on target, and the month that fell furthest behind. */
function Verdict({ data, text }: { data: TargetProgressResponse; text: (v: number) => string }) {
  const total = data.total;
  const done = data.months.filter((m) => m.progress === 1 && m.own);
  const reached = done.filter((m) => m.own!.actual >= m.own!.target);
  const worst = done.filter((m) => m.own!.actual < m.own!.target).sort((a, b) => a.own!.actual - a.own!.target - (b.own!.actual - b.own!.target))[0];
  const ended = data.months.every((m) => m.progress === 1);
  return (
    <p className="lead-text">
      {total && ended && <>سال {faDigits(data.year)} با <b>{percent(total.attainment_pct, 0)}</b> هدف تمام شد. </>}
      {total && !ended && <>تا امروز <b>{percent(total.attainment_pct, 0)}</b> هدف سال محقق شده و برنامه تا امروز {percent(total.target ? (total.expected_to_date / total.target) * 100 : null, 0)} بوده است. </>}
      {done.length > 0 && <>از {faNumber(done.length)} ماهِ کامل، {reached.length ? <><b>{faNumber(reached.length)} ماه</b> به هدف خود رسیده است</> : "هیچ ماهی به هدف خود نرسیده است"}. </>}
      {worst && <>بیشترین کمبود در <b>{MONTHS[worst.month - 1]}</b> بوده: {text(worst.own!.actual)} از {text(worst.own!.target)}.</>}
    </p>
  );
}

function basisNote(data: TargetProgressResponse): string | null {
  if (data.entered_months) {
    const gap = data.total && data.entered_total !== null ? Math.abs(data.entered_total - data.total.target) / (data.total.target || 1) : 0;
    return gap > 0.005 ? "جمع هدف‌های ماهانه با هدف سال یکی نیست، برای همین نمودار تجمعی در اسفند به هدف سال نمی‌رسد. هدف‌ها را در پنل مدیریت بررسی کنید." : null;
  }
  const how = { monthly_targets: "به نسبت هدف‌های ماهانه مبلغ", seasonal: "با الگوی فصلی فروش سال‌های گذشته", days: "به نسبت روزهای هر ماه" }[data.basis!];
  return `برای این بخش هدف ماهانه کامل ثبت نشده است؛ هدف سال ${how} بین ماه‌ها پخش شده و هدف هر ماه تقریبی است.`;
}

/** Target and sales of each month, added up from the start of the year, and beside the years before. */
export function TargetMonths({ switcher }: { switcher: ReactNode }) {
  const { filters } = useFilters();
  const { me } = useApp();
  const [measure] = useMeasure();
  const response = useApi<TargetProgressResponse>("targets/progress/", { ...targetFilters(filters), measure });
  const d = response.data;
  const palette = usePalette();
  const months = d?.months;
  const scale = pickMoneyScale(months?.flatMap((m) => [m.own?.target, m.own?.actual]) ?? []);
  const totalScale = pickMoneyScale([d?.total?.target]);
  const unit = UNIT_LABEL[d?.unit ?? ""] ?? "";
  const unitText = measure === "amount" ? scale.label : unit;
  const short = (v: number | null | undefined, s = scale) => (measure === "amount" ? money(v, s) : faNumber(v));
  const text = (v: number, s = scale) => `${short(v, s)} ${measure === "amount" ? s.label : unit}`;
  const year = faDigits(d?.year ?? "");
  const last = faDigits((d?.year ?? 1) - 1);
  const running = months?.find((m) => m.progress > 0 && m.progress < 1);

  const [bars, lines] = useMemo(() => {
    if (!months) return [{}, {}];
    const base = baseOption(palette);
    const xAxis = { type: "category", data: MONTHS, inverse: true, axisTick: { show: false }, axisLine: { lineStyle: { color: palette.line } },
      axisLabel: { color: palette["text-secondary"], hideOverlap: true } };
    const axis = (s: typeof scale) => ({ type: "value", position: "right", splitNumber: 3, splitLine: { lineStyle: { color: palette.grid } },
      axisLabel: { color: palette["text-secondary"], formatter: (v: number) => short(v, s) } });
    const tooltip = (s: typeof scale, rows: (m: Month) => [string, number | null | undefined, string?][]) => ({
      ...(base.tooltip as object),
      formatter: (items: { dataIndex: number }[]) => {
        const m = months[items[0].dataIndex];
        return [`${MONTHS[m.month - 1]} ${year}${m.progress > 0 && m.progress < 1 ? " (هنوز کامل نشده)" : ""}`,
          ...rows(m).filter(([, v]) => v !== null && v !== undefined).map(([name, v, extra]) => `${name}: <b>${text(v!, s)}</b>${extra ? ` (${extra})` : ""}`)].join("<br>");
      },
    });
    const started = (m: Month) => m.progress > 0;
    return [
      { ...base, xAxis, yAxis: axis(scale),
        tooltip: tooltip(scale, (m) => [["هدف", m.own?.target], ["فروش", started(m) ? m.own?.actual : null, percent(m.own?.attainment_pct, 0)], [`فروش ${last}`, m.previous]]),
        series: [
          { name: "هدف", type: "bar", barMaxWidth: 18, barGap: "12%", data: months.map((m) => m.own?.target ?? null), itemStyle: { color: palette["series-prev"], borderRadius: [4, 4, 0, 0] } },
          { name: "فروش", type: "bar", barMaxWidth: 18, data: months.map((m) => (started(m) ? m.own?.actual ?? null : null)), itemStyle: { color: palette["series-1"], borderRadius: [4, 4, 0, 0] } },
        ] },
      { ...base, grid: { ...(base.grid as object), left: 28 }, xAxis: { ...xAxis, boundaryGap: false }, yAxis: axis(totalScale),
        tooltip: tooltip(totalScale, (m) => [["هدف تا پایان ماه", m.running?.target], ["فروش از اول سال", started(m) ? m.running?.actual : null, percent(m.running?.attainment_pct, 0)]]),
        series: [
          { name: "هدف", type: "line", showSymbol: false, data: months.map((m) => m.running?.target ?? null), lineStyle: { width: 2, type: "dashed", color: palette["series-prev"] }, itemStyle: { color: palette["series-prev"] } },
          { name: "فروش", type: "line", symbolSize: 8, data: months.map((m) => (started(m) ? m.running?.actual ?? null : null)), lineStyle: { width: 3, color: palette["series-1"] }, areaStyle: { color: palette["series-1"], opacity: 0.08 }, itemStyle: { color: palette["series-1"] } },
        ] },
    ];
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [d, palette, measure]);

  const kind = measure === "amount" ? "rial" : "count";
  const max = Math.max(0, ...(months ?? []).map((m) => Math.max(m.own?.target ?? 0, m.own?.actual ?? 0)));
  const sumMax = Math.max(0, ...(months ?? []).map((m) => Math.max(m.running?.target ?? 0, m.running?.actual ?? 0)));
  const note = d?.total || months?.length ? d && basisNote(d) : null;
  const what = [...TARGET_DIMS.filter((k) => filters[k]).map((k) => d?.options[k].find((o) => String(o.value) === filters[k])?.label)].filter(Boolean).join("، ") || "کل شرکت";

  return (
    <>
      <PageHead title="هدف و عملکرد">{d && <>هدف ماه به ماه سال {year}، داده تا {faDate(d.as_of)}</>}</PageHead>
      <TargetFilterBar options={d?.options} />
      {switcher}
      {response.error && <ErrorBox message={response.error} />}
      {response.loading ? <Loading height={480} /> : d && (!months?.length ? (
        <Empty>
          {me && !me.company_target && !TARGET_DIMS.some((k) => filters[k]) ? "هدف کل شرکت برای شما باز نیست. مدیر سامانه می‌تواند آن را باز کند." : <NoTargets what={`هدف ${measure === "amount" ? "مبلغی" : "مقداری"} این بخش`} />}
          <br />از فیلترهای بالا یک واحد، گروه کالا یا واسط فروش را انتخاب کنید.
        </Empty>
      ) : (
        <div className="stack">
          <Card title={`هدف و فروش هر ماه: ${what}`} unit={unitText}>
            <Verdict data={d} text={text} />
            {note && <p className="muted small">{note}</p>}
            <UnitsOnlyNote shown={d.units_only && !filters.target_unit} />
            <div className="legend" aria-hidden="true"><span><i className="sw-fill" />فروش</span><span><i className="sw-prev" />هدف</span></div>
            <Chart option={bars} height={280} ariaLabel={`هدف و فروش هر ماه سال ${year}؛ همین عددها در جدول پایین صفحه است`} />
          </Card>

          <Card title="از اول سال تا هر ماه" unit={measure === "amount" ? totalScale.label : unit}>
            <div className="legend" aria-hidden="true"><span><i className="ln" />جمع فروش</span><span><i className="ln prev" />جمع هدف</span></div>
            <Chart option={lines} height={260} ariaLabel={`جمع هدف و جمع فروش از اول سال ${year}`} />
            {running && <p className="muted small">{MONTHS[running.month - 1]} هنوز کامل نشده است. خط هدف تا پایان ماه را نشان می‌دهد و فروش فقط تا امروز است.</p>}
          </Card>

          <Card title="جدول ماه‌ها" unit={unitText} actions={
            <button type="button" className="btn" onClick={() => downloadCsv(months, ["ماه", "هدف", "فروش", "درصد تحقق", `فروش ${d.year - 1}`, "هدف از اول سال", "فروش از اول سال", "درصد تحقق از اول سال"],
              (m) => { const s = m.progress > 0; return [MONTHS[m.month - 1], m.own?.target ?? null, s ? m.own?.actual ?? null : null, s ? m.own?.attainment_pct ?? null : null, m.previous, m.running?.target ?? null, s ? m.running?.actual ?? null : null, s ? m.running?.attainment_pct ?? null : null]; }, `target-months-${d.year}.csv`)}>
              <Icon name="download" size={18} /> خروجی اکسل
            </button>}>
            <StatusLegend />
            <div className="table-wrap">
              <table className="data sticky-name grouped">
                <thead>
                  <tr><th scope="col" rowSpan={2}>ماه</th><th scope="colgroup" colSpan={4}>همان ماه</th><th scope="colgroup" colSpan={3} className="group-start">از اول سال</th></tr>
                  <tr>{["تحقق", "فروش", "هدف", `فروش ${last}`, "تحقق", "فروش", "هدف"].map((h, i) => <th key={i} scope="col" className={`num${i === 4 ? " group-start" : ""}`}>{h}</th>)}</tr>
                </thead>
                <tbody>
                  {months.map((m) => {
                    const s = m.progress > 0;
                    return (
                      <tr key={m.month}>
                        <th scope="row">{MONTHS[m.month - 1]}{m === running && <small className="muted"> (تا امروز)</small>}</th>
                        <td className="num"><StatusValue cell={m.own} /></td>
                        <td className="num main-value">{columnValue(s ? m.own?.actual : null, kind, scale, max)}</td>
                        <td className="num">{columnValue(m.own?.target, kind, scale, max)}</td>
                        <td className="num">{columnValue(m.previous, kind, scale, max)}</td>
                        <td className="num group-start"><StatusValue cell={m.running} /></td>
                        <td className="num main-value">{columnValue(s ? m.running?.actual : null, kind, scale, sumMax)}</td>
                        <td className="num">{columnValue(m.running?.target, kind, scale, sumMax)}</td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </Card>

          {d.years.length > 1 && (
            <Card title="کنار سال‌های قبل" unit={measure === "amount" ? totalScale.label : unit}>
              <div className="year-rows">
                {[...d.years].reverse().map((y) => (
                  <div key={y.year}>
                    <strong>{faDigits(y.year)}</strong>
                    <Bullet block={{ ...y, forecast: null, forecast_pct: null, required_per_month: null }} label={`تحقق ${percent(y.attainment_pct, 0)}`} />
                    <span>{short(y.actual, totalScale)} از {short(y.target, totalScale)}</span>
                    <b>{percent(y.attainment_pct, 0)}</b>
                    {y.complete ? <span className="muted small">سال کامل</span> : <Status status={y.status} />}
                  </div>
                ))}
              </div>
            </Card>
          )}
        </div>
      ))}
    </>
  );
}
