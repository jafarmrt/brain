import { useMemo, type ReactNode } from "react";

import type { DailyResponse } from "../api";
import { Card, Delta, ErrorBox, Loading, PageHead } from "../components/bits";
import { baseOption, Chart, usePalette } from "../components/Chart";
import { FilterBar, PeriodPills } from "../components/FilterBar";
import { columnValue, faDigits, faNumber, money, MONTHS, pickMoneyScale } from "../format";
import { useApi, useFilters } from "../hooks";

/** Days of one month. The month is the running one until another is chosen. */
export function Daily({ switcher }: { switcher: ReactNode }) {
  const { filters } = useFilters();
  const daily = useApi<DailyResponse>("daily/", filters);
  const d = daily.data;
  const palette = usePalette();
  const dayScale = pickMoneyScale([d?.total, d?.previous_full]);
  const name = d ? `${MONTHS[d.month - 1]} ${faDigits(d.year)}` : "";
  const before = d ? `${MONTHS[d.month - 1]} ${faDigits(d.year - 1)}` : "";

  const [bars, lines] = useMemo(() => {
    if (!d) return [{}, {}];
    const base = baseOption(palette);
    const fmt = (v: number | null) => (v === null || v === undefined ? "—" : `${money(v, dayScale)} ${dayScale.label}`);
    const days = d.days.map((x) => faDigits(x.day));
    const xAxis = { type: "category", data: days, inverse: true, axisTick: { show: false }, axisLine: { lineStyle: { color: palette.line } }, axisLabel: { color: palette["text-secondary"] } };
    const yAxis = { type: "value", position: "right", splitNumber: 3, splitLine: { lineStyle: { color: palette.grid } },
      axisLabel: { color: palette["text-secondary"], formatter: (v: number) => money(v, dayScale) } };
    const title = (index: number) => `${d.days[index].weekday} ${faDigits(d.days[index].day)} ${MONTHS[d.month - 1]}`;
    const tooltip = {
      ...(base.tooltip as object),
      formatter: (items: { dataIndex: number; seriesName: string; value: number | null }[]) =>
        [title(items[0].dataIndex), ...items.map((i) => `${i.seriesName}: <b>${fmt(i.value)}</b>`)].join("<br>"),
    };
    return [
      { ...base, tooltip, xAxis, yAxis, series: [{ name: "فروش روز", type: "bar", barMaxWidth: 22, data: d.days.map((x) => x.value),
        itemStyle: { color: palette["series-1"], borderRadius: [4, 4, 0, 0] } }] },
      { ...base, tooltip, xAxis: { ...xAxis, boundaryGap: false }, yAxis, series: [
        { name: before, type: "line", showSymbol: false, data: d.days.map((x) => x.running_previous), lineStyle: { width: 2, type: "dashed", color: palette["series-prev"] }, itemStyle: { color: palette["series-prev"] } },
        { name, type: "line", showSymbol: false, data: d.days.map((x) => x.running), lineStyle: { width: 3, color: palette["series-1"] }, areaStyle: { color: palette["series-1"], opacity: 0.08 }, itemStyle: { color: palette["series-1"] } },
      ] },
    ];
  }, [d, palette, dayScale, name, before]);

  const largest = Math.max(0, ...(d?.days ?? []).map((x) => x.running ?? 0));
  const running = !!d && d.to_day > 0 && d.to_day < d.days.length;
  return (
    <>
      <PageHead title="روند فروش">فروش هر روزِ یک ماه</PageHead>
      <FilterBar showPeriod={false} />
      {switcher}
      {daily.error && <ErrorBox message={daily.error} />}
      <div className="stack">
        {daily.loading ? <Loading height={420} /> : d && (
          <>
            <Card title={`فروش روزانه ${name}`} unit={`خالص بدون مالیات، ${dayScale.label}${running ? `؛ تا روز ${faDigits(d.to_day)}` : ""}`}
              actions={<div className="status-chips"><PeriodPills wholeYear="آخرین ماه" /></div>}>
              <div className="facts">
                <div className="fact"><span>{running ? "فروش تا این روز ماه" : "فروش ماه"}</span><b>{money(d.total, dayScale)}</b><Delta change={d.change_pct} words /></div>
                <div className="fact"><span>{running ? `تا همین روزِ ${before}` : before}</span><b>{money(d.previous, dayScale)}</b></div>
                {running && <div className="fact"><span>کل {before}</span><b>{money(d.previous_full, dayScale)}</b></div>}
              </div>
              <Chart option={bars} height={260} ariaLabel={`فروش هر روز ${name}؛ جدول روزها پایین صفحه است`} />
            </Card>
            <Card title="جمع از اول ماه" unit={dayScale.label}>
              <div className="legend" aria-hidden="true"><span><i className="ln" />{name}</span><span><i className="ln prev" />{before}</span></div>
              <Chart option={lines} height={240} ariaLabel={`جمع فروش از اول ${name} در برابر ${before}`} />
            </Card>
            <details className="card">
              <summary>همین عددها در جدول</summary>
              <div className="table-wrap">
                <table className="data">
                  <thead><tr><th scope="col">روز</th><th scope="col" className="num">فروش روز</th><th scope="col" className="num">جمع از اول ماه</th><th scope="col" className="num">جمع پارسال تا همین روز</th></tr></thead>
                  <tbody>
                    {d.days.map((x) => (
                      <tr key={x.day}><th scope="row">{x.weekday} {faNumber(x.day)}</th>
                        <td className="num">{columnValue(x.value, "rial", dayScale, largest)}</td>
                        <td className="num">{columnValue(x.running, "rial", dayScale, largest)}</td>
                        <td className="num">{columnValue(x.running_previous, "rial", dayScale, largest)}</td></tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </details>
          </>
        )}
      </div>
    </>
  );
}
